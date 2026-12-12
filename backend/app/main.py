from __future__ import annotations

import asyncio
import hashlib
import re
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.aws_store import store
from app.batcher import compute_batches, recalculate_batch_for_override
from app.config import ROOT_DIR, settings
from app.llm import order_llm
from app.models import (
    ApproveOrderRequest,
    ChangePasswordRequest,
    ClaimOrderRequest,
    CreateFeedbackRequest,
    CreateItemRequest,
    CreateOperatorRequest,
    CreatePolicyRequest,
    CreateVendorRequest,
    DispatchBatchRequest,
    FeedbackItem,
    IncomingMessageRequest,
    InventoryItem,
    NotifyCustomerRequest,
    OperatorAuthRequest,
    OperatorProfile,
    OrderPublic,
    OrderStatus,
    PolishDeclineRequest,
    PolicyChunk,
    RejectOrderRequest,
    RestockItemRequest,
    Vendor,
    Zone,
)
from app.rag import rag_engine
from app.seed import ITEMS, OPERATORS, POLICIES, VENDORS, ZONES, build_initial_orders


def _resolve_actor(x_operator_id: str | None) -> OperatorProfile | None:
    if not x_operator_id:
        return None
    row = store.get_operator_raw(x_operator_id.strip())
    if not row:
        raise HTTPException(status_code=401, detail="Invalid operator session")
    return store._strip_op_secret(row)


def _require_role(
    actor: OperatorProfile | None,
    allowed_roles: set[str],
    vendor_id: str | None = None,
) -> str:
    if not actor:
        return "OPERATOR"
    role = (actor.role or "Operator").strip().lower()
    if role not in allowed_roles:
        raise HTTPException(status_code=403, detail=f"{actor.role} role is not permitted for this action.")
    if role == "lala" and vendor_id is not None and actor.assigned_vendor_id != vendor_id:
        raise HTTPException(
            status_code=403,
            detail=f"Lala access is restricted to {actor.assigned_vendor_name or actor.assigned_vendor_id}.",
        )
    return actor.name


def _clean_phone_digits(raw: str | None) -> str | None:
    if not raw:
        return None
    digits = re.sub(r"\D", "", raw.split("@")[0])
    if 10 <= len(digits) <= 13:
        return digits
    return None


def _mask_sender(sender_id: str, phone_number: str | None = None) -> tuple[str, str, str, str | None]:
    if sender_id == "simulator" or sender_id.startswith("sim"):
        suffix = (re.sub(r"\D", "", sender_id)[-3:] or "001").zfill(3)
        raw_digits = _clean_phone_digits(phone_number or sender_id)
        return f"SIM-{suffix}", f"Demo Simulator ({suffix})", f"+92 3XX-XXXX{suffix}", raw_digits

    raw_digits = _clean_phone_digits(phone_number)
    if not raw_digits and sender_id.endswith("@c.us"):
        raw_digits = _clean_phone_digits(sender_id)

    digest = hashlib.sha1(sender_id.encode("utf-8")).hexdigest().upper()
    label = f"Demo Student #{digest[:3]}"
    if raw_digits:
        cc = raw_digits[:2]
        tail = raw_digits[-3:]
        masked = f"+{cc} XXX-XXXX{tail}"
    else:
        masked = "WhatsApp Private ID (Use WA Ping)"
    return f"CUST-{digest[:6]}", label, masked, raw_digits


async def _send_whatsapp_message(recipient_id: str, text: str) -> dict[str, Any]:
    if not recipient_id or recipient_id == "simulator" or recipient_id.startswith("sim"):
        return {"sent": False, "mode": "simulator_only"}
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(
                f"{settings.whatsapp_bridge_url}/send",
                json={"to": recipient_id, "message": text},
            )
            return {"sent": resp.status_code == 200, "bridge_response": resp.json()}
    except Exception as exc:
        return {"sent": False, "error": str(exc)}


_WA_STATUS_CACHE: dict[str, Any] = {"connected": False, "state": "INITIALIZING", "qr_available": False}


async def _fetch_whatsapp_status() -> dict[str, Any]:
    global _WA_STATUS_CACHE
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(2.5, connect=0.5)) as client:
            resp = await client.get(f"{settings.whatsapp_bridge_url}/status")
            if resp.status_code == 200:
                _WA_STATUS_CACHE = resp.json()
                return _WA_STATUS_CACHE
    except Exception:
        pass
    _WA_STATUS_CACHE = {"connected": False, "state": "BRIDGE_OFFLINE", "qr_available": False}
    return _WA_STATUS_CACHE


async def _expiry_sweeper_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(store.expire_stale_holds)
        except Exception as exc:
            print(f"[Sweeper] error: {exc}")
        await asyncio.sleep(15)


async def _wa_poller_loop() -> None:
    while True:
        await _fetch_whatsapp_status()
        await asyncio.sleep(3)


async def _warm_rag_cache() -> None:
    try:
        policies = await asyncio.to_thread(store.list_policies)
        items = await asyncio.to_thread(store.list_items)
        count = await asyncio.to_thread(rag_engine.warm_embeddings, policies, items)
        print(f"[RAG] Pre-warmed {count} Cohere Embed v4 vectors.")
    except Exception as exc:
        print(f"[RAG] Warmup skipped: {exc}")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        await asyncio.to_thread(store.ensure_infrastructure)
    except Exception as exc:
        print(f"[Infra] Startup ensure_infrastructure warning: {exc}")
    await _fetch_whatsapp_status()
    t1 = asyncio.create_task(_expiry_sweeper_loop())
    t2 = asyncio.create_task(_wa_poller_loop())
    t3 = asyncio.create_task(_warm_rag_cache())
    try:
        yield
    finally:
        t1.cancel()
        t2.cancel()
        t3.cancel()


app = FastAPI(
    title="Karobar Desk — GIKI & Multi-Store Order & Dispatch API",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "aws_region": settings.aws_region,
        "s3_bucket": settings.s3_bucket_name,
        "bedrock_model": settings.bedrock_model_id,
        "hold_ttl_seconds": settings.hold_ttl_seconds,
        "whatsapp": _WA_STATUS_CACHE,
        "synthetic_data_notice": "All demo records are synthetic or anonymised. No real PII is exposed.",
    }


@app.get("/api/whatsapp/status")
async def whatsapp_live_status():
    return await _fetch_whatsapp_status()


@app.post("/api/whatsapp/pair-code")
async def whatsapp_pair_code(payload: dict[str, Any]):
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{settings.whatsapp_bridge_url}/pair-code",
                json={"phone_number": payload.get("phone_number", "")},
            )
            data = resp.json()
            if resp.status_code != 200:
                raise HTTPException(status_code=resp.status_code, detail=data.get("error", "Pairing code error"))
            return data
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc))


def _build_customer_directory(orders: list[OrderPublic]) -> list[dict[str, Any]]:
    by_cust: dict[str, dict[str, Any]] = {}
    for o in orders:
        entry = by_cust.get(o.customer_key)
        if not entry:
            entry = {
                "customer_key": o.customer_key,
                "customer_alias": o.customer_alias,
                "customer_phone_masked": o.customer_phone_masked,
                "channel": o.channel,
                "last_zone_name": o.drop_zone_name if o.drop_zone_name != "N/A" else "Not specified yet",
                "last_landmark": o.room_or_landmark,
                "last_seen": o.updated_at,
                "order_count": 0,
                "inquiry_count": 0,
                "total_spent_pkr": 0,
                "recent_orders": [],
            }
            by_cust[o.customer_key] = entry
        if o.status == OrderStatus.AUTO_REPLIED or o.intent == "INQUIRY":
            entry["inquiry_count"] += 1
        else:
            entry["order_count"] += 1
        if o.status in {OrderStatus.APPROVED, OrderStatus.BATCHED, OrderStatus.DISPATCHED, OrderStatus.DELIVERED}:
            entry["total_spent_pkr"] += o.subtotal_pkr
        if o.drop_zone_name and o.drop_zone_name != "N/A" and entry["last_zone_name"] == "Not specified yet":
            entry["last_zone_name"] = o.drop_zone_name
        entry["recent_orders"].append(
            {
                "order_id": o.order_id,
                "status": o.status.value,
                "vendor_name": o.vendor_name,
                "raw_message": o.raw_message,
                "ai_reply_draft": o.ai_reply_draft,
                "items_text": ", ".join(f"{l.quantity}x {l.item_name}" for l in o.items) or o.raw_message,
                "subtotal_pkr": o.subtotal_pkr,
                "delivery_pkr": o.est_solo_delivery_pkr,
                "drop_zone_name": o.drop_zone_name,
                "room_or_landmark": o.room_or_landmark,
                "requested_slot": o.requested_slot,
                "created_at": o.created_at,
            }
        )
    return sorted(by_cust.values(), key=lambda c: c["last_seen"], reverse=True)


def _build_state_sync() -> dict[str, Any]:
    cached = store.get_cached_snapshot()
    if cached is not None:
        return cached

    data = store.fetch_all_parallel()
    operators = data["operators"]
    zones: list[Zone] = data["zones"]
    vendors: list[Vendor] = data["vendors"]
    items: list[InventoryItem] = data["items"]
    policies: list[PolicyChunk] = data["policies"]
    orders: list[OrderPublic] = data["orders"]
    dispatched_batches = data["batches"]
    audit = data["audit"]

    expired_now = store.expire_stale_holds(existing_orders=orders)
    if expired_now:
        data = store.fetch_all_parallel()
        operators = data["operators"]
        zones = data["zones"]
        vendors = data["vendors"]
        items = data["items"]
        policies = data["policies"]
        orders = data["orders"]
        dispatched_batches = data["batches"]
        audit = data["audit"]

    vendors_by_id = {v.vendor_id: v for v in vendors}
    zones_by_id = {z.zone_id: z for z in zones}
    items_by_id = {i.item_id: i for i in items}
    proposed_batches = compute_batches(orders, vendors_by_id, zones_by_id, items_by_id)

    pending_count = sum(1 for o in orders if o.status in {OrderStatus.PENDING_APPROVAL, OrderStatus.NEEDS_INFO})
    approved_count = sum(1 for o in orders if o.status == OrderStatus.APPROVED)
    auto_replied_count = sum(1 for o in orders if o.status == OrderStatus.AUTO_REPLIED)
    total_reserved_units = sum(i.stock_reserved for i in items)
    all_batches = proposed_batches + dispatched_batches
    total_savings_pkr = sum(b.savings_pkr for b in all_batches)
    total_platform_fee_pkr = sum(b.platform_fee_pkr for b in all_batches)
    trips_eliminated = sum(max(0, len(b.order_ids) - 1) for b in all_batches)
    active_rider_tasks = sum(1 for b in dispatched_batches if b.status != "COMPLETED")

    snap = {
        "operators": [op.model_dump() for op in operators],
        "zones": [z.model_dump() for z in zones],
        "vendors": [v.model_dump() for v in vendors],
        "items": [i.model_dump() for i in items],
        "policies": [p.model_dump() for p in policies],
        "orders": [o.model_dump(mode="json") for o in orders],
        "customers": _build_customer_directory(orders),
        "proposed_batches": [b.model_dump(mode="json") for b in proposed_batches],
        "dispatched_batches": [b.model_dump(mode="json") for b in dispatched_batches],
        "audit": [e.model_dump() for e in audit],
        "feedback": [f.model_dump() for f in data.get("feedback", [])],
        "stats": {
            "pending_approvals": pending_count,
            "approved_awaiting_batch": approved_count,
            "auto_replied_chats": auto_replied_count,
            "active_held_units": total_reserved_units,
            "total_savings_pkr": total_savings_pkr,
            "total_platform_fee_pkr": total_platform_fee_pkr,
            "trips_eliminated": trips_eliminated,
            "active_rider_tasks": active_rider_tasks,
            "hold_ttl_seconds": settings.hold_ttl_seconds,
        },
        "aws_info": {
            "region": settings.aws_region,
            "s3_bucket": settings.s3_bucket_name,
            "bedrock_model": settings.bedrock_model_id,
            "embed_model": settings.bedrock_embed_model_id,
            "meganova_backup_configured": bool(settings.meganova_api_key),
        },
    }
    store.set_cached_snapshot(snap)
    return snap


@app.get("/api/state")
async def get_state():
    state = await asyncio.to_thread(_build_state_sync)
    out = dict(state)
    out["whatsapp"] = _WA_STATUS_CACHE
    return out


@app.post("/api/demo/reset")
async def reset_demo(x_operator_id: str | None = Header(default=None)):
    def _do():
        actor = _resolve_actor(x_operator_id)
        _require_role(actor, {"admin"})
        order_llm.clear_history()
        store.ensure_infrastructure()
        res = store.seed_all(ZONES, VENDORS, ITEMS, POLICIES, build_initial_orders(), operators=OPERATORS, reset=True)
        try:
            rag_engine.warm_embeddings(POLICIES, ITEMS)
        except Exception:
            pass
        return res

    counts = await asyncio.to_thread(_do)
    return {"status": "reset_complete", "seeded": counts}


# --- Operator Auth & Exclusive Task Claiming ---
@app.get("/api/operators")
async def list_operators():
    ops = await asyncio.to_thread(store.list_operators)
    return {"operators": [o.model_dump() for o in ops]}


@app.post("/api/operators/login")
async def operator_login(req: OperatorAuthRequest):
    ident = (req.username or req.name or "").strip()
    pw = (req.password or "").strip()
    if not ident or not pw:
        raise HTTPException(status_code=400, detail="Username and password are required")
    try:
        op = await asyncio.to_thread(store.verify_operator_login, ident, pw)
        return {"operator": op.model_dump()}
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc))


@app.post("/api/operators")
async def create_operator(req: CreateOperatorRequest):
    try:
        op = await asyncio.to_thread(
            store.create_operator_account,
            req.username,
            req.name,
            req.password,
            req.role,
            req.admin_operator_id,
            req.assigned_vendor_id,
        )
        return {"operator": op.model_dump()}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/operators/{operator_id}")
async def delete_operator(operator_id: str, admin_operator_id: str):
    try:
        await asyncio.to_thread(store.delete_operator, operator_id, admin_operator_id)
        return {"deleted": operator_id}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except KeyError:
        raise HTTPException(status_code=404, detail="Operator not found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/operators/{operator_id}/password")
async def change_operator_password(operator_id: str, req: ChangePasswordRequest):
    try:
        updated = await asyncio.to_thread(
            store.change_operator_password,
            operator_id,
            req.current_password,
            req.new_password,
        )
        return {"operator": updated.model_dump()}
    except KeyError:
        raise HTTPException(status_code=404, detail="Operator not found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/operators/{operator_id}/heartbeat")
async def operator_heartbeat(operator_id: str):
    await asyncio.to_thread(store.touch_operator, operator_id)
    return {"ok": True}


@app.post("/api/orders/{order_id}/claim")
async def claim_order(order_id: str, req: ClaimOrderRequest, x_operator_id: str | None = Header(default=None)):
    def _do():
        actor = _resolve_actor(x_operator_id)
        found = store.get_order_with_raw_id(order_id)
        if not found:
            raise KeyError(order_id)
        _require_role(actor, {"admin", "operator"})
        return store.claim_order(order_id, req.operator_id, req.operator_name)

    try:
        updated = await asyncio.to_thread(_do)
        return {"order": updated.model_dump(mode="json")}
    except KeyError:
        raise HTTPException(status_code=404, detail="Order not found")


@app.post("/api/messages/incoming")
async def ingest_incoming_message(req: IncomingMessageRequest):
    def _process():
        zones = store.list_zones()
        vendors = store.list_vendors()
        items = store.list_items()
        policies = store.list_policies()

        customer_key, alias, masked_phone, raw_digits = _mask_sender(req.sender_id, req.phone_number)
        reply_text, provider_used, placed_orders = order_llm.run_turn(
            message=req.message,
            customer_key=customer_key,
            customer_alias=alias,
            masked_phone=masked_phone,
            raw_sender_id=req.sender_id,
            raw_phone_digits=raw_digits,
            channel=req.channel,
            zones=zones,
            vendors=vendors,
            items=items,
            policies=policies,
        )

        # If AI called place_orders and queued PENDING_APPROVAL order(s), wait for Operator approval!
        if placed_orders:
            summary_lines = "\n".join(
                f"• *{o.vendor_name}*: {', '.join(f'{l.quantity}x {l.item_name}' for l in o.items)} "
                f"(Items Subtotal excl. delivery: *Rs. {o.subtotal_pkr}*, Ref: *{o.order_id}*)"
                for o in placed_orders
            )
            pending_ack = (
                f"Assalam o Alaikum! Your order request is on a *10-min Temp Hold* awaiting Operator verification:\n"
                f"{summary_lines}\n"
                f"• Destination: *{placed_orders[0].drop_zone_name}*\n"
                f"You will receive your final confirmation receipt with delivery fee and Operator-assigned delivery time once approved."
            )
            return placed_orders, False, pending_ack if req.channel == "whatsapp" else ""

        # Otherwise (inquiry, multi-store clarification, missing location, shortage, off-topic, history) -> OP-less reply!
        now_iso = datetime.now(timezone.utc).isoformat()
        inq = OrderPublic(
            order_id=f"INQ-{uuid.uuid4().hex[:6].upper()}",
            customer_key=customer_key,
            customer_alias=alias,
            customer_phone_masked=masked_phone,
            raw_message=req.message,
            channel=req.channel,
            intent="INQUIRY",
            items=[],
            vendor_id="N/A",
            vendor_name="N/A",
            drop_zone_id="N/A",
            drop_zone_name="N/A",
            room_or_landmark="",
            requested_slot="N/A",
            subtotal_pkr=0,
            est_solo_delivery_pkr=0,
            total_weight_kg=0.0,
            ai_reply_draft=reply_text,
            ai_provider_used=provider_used,
            rag_sources_used=[],
            status=OrderStatus.AUTO_REPLIED,
            auto_replied=True,
            created_at=now_iso,
            updated_at=now_iso,
        )
        store.save_order(inq, customer_raw_id=req.sender_id, customer_phone_raw=raw_digits)
        store.log_audit("AI_AGENT", "AUTO_REPLIED_OP_LESS", inq.order_id, {"provider": provider_used})
        return [inq], True, reply_text

    orders, auto_replied, notice_text = await asyncio.to_thread(_process)
    wa_auto = {"sent": False}
    if notice_text and req.channel == "whatsapp":
        wa_auto = await _send_whatsapp_message(req.sender_id, notice_text)

    return {
        "created_orders": [o.model_dump(mode="json") for o in orders],
        "auto_replied": auto_replied,
        "whatsapp_auto_reply": wa_auto,
    }


@app.post("/api/orders/{order_id}/approve")
async def approve_order(order_id: str, req: ApproveOrderRequest, x_operator_id: str | None = Header(default=None)):
    def _do():
        actor = _resolve_actor(x_operator_id or req.operator_id)
        found = store.get_order_with_raw_id(order_id)
        if not found:
            raise KeyError(order_id)
        actor_name = _require_role(actor, {"admin", "operator"})
        zones_by_id = {z.zone_id: z for z in store.list_zones()}
        zname = zones_by_id[req.drop_zone_id].name if req.drop_zone_id and req.drop_zone_id in zones_by_id else None
        return store.approve_order(
            order_id=order_id,
            edited_reply=req.edited_reply,
            requested_slot=req.requested_slot,
            drop_zone_id=req.drop_zone_id,
            drop_zone_name=zname,
            override_subtotal_pkr=req.override_subtotal_pkr,
            operator_note=req.operator_note,
            operator_name=req.operator_name or actor_name,
        )

    try:
        updated, raw_id = await asyncio.to_thread(_do)
    except KeyError:
        raise HTTPException(status_code=404, detail="Order not found")
    except ValueError as err:
        raise HTTPException(status_code=409, detail=str(err))

    wa_delivery = {"sent": False}
    if req.send_whatsapp:
        wa_delivery = await _send_whatsapp_message(raw_id, updated.ai_reply_draft)

    return {"order": updated.model_dump(mode="json"), "whatsapp_delivery": wa_delivery}


@app.post("/api/orders/{order_id}/reject")
async def reject_order(order_id: str, req: RejectOrderRequest, x_operator_id: str | None = Header(default=None)):
    def _do():
        actor = _resolve_actor(x_operator_id or req.operator_id)
        found = store.get_order_with_raw_id(order_id)
        if not found:
            raise KeyError(order_id)
        order, _ = found
        actor_name = _require_role(actor, {"admin", "operator"})
        items_summary = ", ".join(f"{l.quantity}x {l.item_name}" for l in order.items) or "your request"
        reply = req.edited_reply
        if not reply:
            reply = order_llm.draft_rejection_reply(items_summary, req.reason, order.customer_alias)
        res = store.reject_or_expire_order(
            order_id,
            OrderStatus.REJECTED,
            req.reason,
            edited_reply=reply,
            operator_name=req.operator_name or actor_name,
        )
        if not res:
            raise ValueError(f"Order {order_id} is already {order.status.value}")
        return res

    try:
        updated, raw_id = await asyncio.to_thread(_do)
    except KeyError:
        raise HTTPException(status_code=404, detail="Order not found")
    except ValueError as err:
        raise HTTPException(status_code=409, detail=str(err))

    wa_delivery = {"sent": False}
    if req.send_whatsapp:
        wa_delivery = await _send_whatsapp_message(raw_id, updated.ai_reply_draft)

    return {"order": updated.model_dump(mode="json"), "whatsapp_delivery": wa_delivery}


@app.post("/api/orders/{order_id}/polish-decline")
async def polish_decline_message(order_id: str, req: PolishDeclineRequest, x_operator_id: str | None = Header(default=None)):
    def _do():
        actor = _resolve_actor(x_operator_id)
        found = store.get_order_with_raw_id(order_id)
        if not found:
            raise KeyError(order_id)
        order, _ = found
        _require_role(actor, {"admin", "operator"})
        items_summary = ", ".join(f"{l.quantity}x {l.item_name}" for l in order.items) or order.raw_message[:80] or "your request"
        polished = order_llm.polish_rejection_reply(
            raw_note=req.raw_note,
            order_summary=items_summary,
            customer_alias=order.customer_alias,
            reason=req.reason,
        )
        return {"polished_reply": polished}

    try:
        return await asyncio.to_thread(_do)
    except KeyError:
        raise HTTPException(status_code=404, detail="Order not found")


@app.post("/api/orders/{order_id}/expire-now")
async def expire_order_now(order_id: str, x_operator_id: str | None = Header(default=None)):
    def _do():
        actor = _resolve_actor(x_operator_id)
        found = store.get_order_with_raw_id(order_id)
        if not found:
            return None
        _require_role(actor, {"admin", "operator"})
        return store.reject_or_expire_order(
            order_id,
            OrderStatus.EXPIRED,
            "Operator simulated hold timeout; reserved stock returned to available.",
        )

    res = await asyncio.to_thread(_do)
    if not res:
        raise HTTPException(status_code=409, detail="Order not pending or not found")
    return {"order": res[0].model_dump(mode="json")}


@app.get("/api/customers/{customer_key}/reveal")
async def reveal_customer_contact(customer_key: str, x_operator_id: str | None = Header(default=None)):
    actor = await asyncio.to_thread(_resolve_actor, x_operator_id)
    actor_name = _require_role(actor, {"admin", "operator"})
    found = await asyncio.to_thread(store.get_customer_raw_id, customer_key)
    if not found:
        raise HTTPException(status_code=404, detail="Customer contact not found")
    raw_id, alias, raw_phone = found
    digits = _clean_phone_digits(raw_phone) or (_clean_phone_digits(raw_id) if raw_id.endswith("@c.us") else None)
    await asyncio.to_thread(store.log_audit, actor_name, "REVEAL_PICKUP_CONTACT", customer_key, {"alias": alias, "has_phone": bool(digits)})
    if not digits:
        return {
            "customer_key": customer_key,
            "customer_alias": alias,
            "phone_for_pickup_call": None,
            "note": "WhatsApp privacy LID hidden by Meta — use 'Ping on WhatsApp' button to notify/call.",
        }
    return {"customer_key": customer_key, "customer_alias": alias, "phone_for_pickup_call": f"+{digits}"}


@app.post("/api/customers/{customer_key}/notify")
async def notify_customer_pickup(customer_key: str, req: NotifyCustomerRequest, x_operator_id: str | None = Header(default=None)):
    actor = await asyncio.to_thread(_resolve_actor, x_operator_id)
    actor_name = _require_role(actor, {"admin", "operator"})
    found = await asyncio.to_thread(store.get_customer_raw_id, customer_key)
    if not found:
        raise HTTPException(status_code=404, detail="Customer contact not found")
    raw_id, alias, raw_phone = found
    wa_res = await _send_whatsapp_message(raw_id, req.message)
    op_label = (req.operator_name or actor_name or "Operator").strip()

    def _log_msg():
        now_iso = datetime.now(timezone.utc).isoformat()
        digits = _clean_phone_digits(raw_phone) or (_clean_phone_digits(raw_id) if raw_id.endswith("@c.us") else None)
        cc = digits[:2] if digits else ""
        tail = digits[-3:] if digits else ""
        masked = f"+{cc} XXX-XXXX{tail}" if digits else "WhatsApp Private ID (Use WA Ping)"
        opm = OrderPublic(
            order_id=f"OPM-{uuid.uuid4().hex[:6].upper()}",
            customer_key=customer_key,
            customer_alias=alias,
            customer_phone_masked=masked,
            raw_message=f"[Operator Message — {op_label}]",
            channel="whatsapp" if raw_id != "simulator" else "simulator",
            intent="INQUIRY",
            vendor_name="N/A",
            drop_zone_name="N/A",
            requested_slot="N/A",
            ai_reply_draft=req.message,
            ai_provider_used=f"operator:{op_label}",
            status=OrderStatus.OP_MESSAGE,
            auto_replied=False,
            assigned_operator_name=op_label,
            created_at=now_iso,
            updated_at=now_iso,
            is_synthetic=False,
        )
        store.save_order(opm, customer_raw_id=raw_id, customer_phone_raw=digits)
        store.log_audit(
            op_label,
            "OPERATOR_WHATSAPP_SENT",
            customer_key,
            {"alias": alias, "order_id": opm.order_id, "sent_via_wa": wa_res.get("sent", False)},
        )
        return opm

    saved_msg = await asyncio.to_thread(_log_msg)
    return {"customer_key": customer_key, "whatsapp": wa_res, "message_log": saved_msg.model_dump(mode="json")}


@app.post("/api/vendors")
async def create_vendor(req: CreateVendorRequest, x_operator_id: str | None = Header(default=None)):
    def _do():
        actor = _resolve_actor(x_operator_id)
        actor_name = _require_role(actor, {"admin", "operator"})
        zones = {z.zone_id: z for z in store.list_zones()}
        if req.zone_id not in zones:
            raise KeyError("Unknown pickup hub zone_id")
        slug = re.sub(r"[^a-z0-9]+", "_", req.name.lower()).strip("_")[:18] or "shop"
        base_fee = 60 if req.location_type == "INSIDE_GIKI" else max(60, int(req.solo_fee_pkr))
        vendor = Vendor(
            vendor_id=f"v_{slug}_{uuid.uuid4().hex[:4]}",
            name=req.name.strip(),
            location_type=req.location_type,
            zone_id=req.zone_id,
            category=req.category.strip() or "General",
            service_type=req.service_type.strip() or ("Outside-GIKI Shops" if req.location_type == "OUTSIDE_GIKI" else "Food & Drinks"),
            base_batch_fee_pkr=base_fee,
            solo_fee_pkr=base_fee,
            open_hour_pkt=req.open_hour_pkt,
            close_hour_pkt=req.close_hour_pkt,
            cutoff_note=req.cutoff_note.strip() or f"Managed store · Standard Rs. {base_fee} delivery",
            is_synthetic=False,
        )
        saved = store.put_vendor(vendor)
        store.log_audit(actor_name, "ADD_VENDOR", saved.vendor_id, {"name": saved.name, "location": saved.location_type})
        return saved

    try:
        vendor = await asyncio.to_thread(_do)
        return {"vendor": vendor.model_dump()}
    except KeyError:
        raise HTTPException(status_code=400, detail="Unknown pickup hub zone_id")


@app.post("/api/items")
async def create_item(req: CreateItemRequest, x_operator_id: str | None = Header(default=None)):
    def _do():
        actor = _resolve_actor(x_operator_id)
        actor_name = _require_role(actor, {"admin", "lala"}, vendor_id=req.vendor_id)
        vendors = {v.vendor_id: v for v in store.list_vendors()}
        if req.vendor_id not in vendors:
            raise KeyError("Unknown vendor_id")
        v = vendors[req.vendor_id]
        item = InventoryItem(
            item_id=f"itm_{uuid.uuid4().hex[:6]}",
            vendor_id=v.vendor_id,
            vendor_name=v.name,
            name=req.name,
            aliases=req.aliases or [req.name.lower()],
            category=req.category,
            unit=req.unit,
            price_pkr=req.price_pkr,
            weight_kg=req.weight_kg,
            stock_available=req.stock_available,
            fragile=req.fragile,
        )
        store.put_item(item)
        store.log_audit(actor_name, "ADD_INVENTORY_ITEM", item.item_id, {"name": item.name, "stock": item.stock_available, "vendor_id": v.vendor_id})
        return item

    try:
        item = await asyncio.to_thread(_do)
        return {"item": item.model_dump()}
    except KeyError:
        raise HTTPException(status_code=400, detail="Unknown vendor_id")


class VoiceOrCallEventRequest(BaseModel):
    sender_id: str
    event_type: str
    reply_sent: str


@app.post("/api/messages/voice-or-call")
async def log_voice_or_call(req: VoiceOrCallEventRequest):
    def _do():
        ckey, alias, masked, raw_digits = _mask_sender(req.sender_id, None)
        now_iso = datetime.now(timezone.utc).isoformat()
        inq = OrderPublic(
            order_id=f"INQ-{uuid.uuid4().hex[:6].upper()}",
            customer_key=ckey,
            customer_alias=alias,
            customer_phone_masked=masked,
            raw_message=f"[{req.event_type}]",
            channel="whatsapp",
            intent="INQUIRY",
            vendor_name="N/A",
            drop_zone_name="N/A",
            requested_slot="N/A",
            ai_reply_draft=req.reply_sent,
            ai_provider_used="wa-guard",
            status=OrderStatus.AUTO_REPLIED,
            auto_replied=True,
            created_at=now_iso,
            updated_at=now_iso,
            is_synthetic=False,
        )
        store.save_order(inq, customer_raw_id=req.sender_id, customer_phone_raw=raw_digits)
        store.log_audit("WA_BRIDGE", f"AUTO_HANDLED_{req.event_type}", ckey, {"alias": alias})
        return inq

    inq = await asyncio.to_thread(_do)
    return {"logged": True, "order_id": inq.order_id}


@app.get("/api/feedback")
async def list_feedback():
    items = await asyncio.to_thread(store.list_feedback)
    return {"feedback": [f.model_dump() for f in items]}


@app.post("/api/feedback")
async def create_feedback(req: CreateFeedbackRequest):
    fb = FeedbackItem(
        feedback_id=f"FB-{uuid.uuid4().hex[:6].upper()}",
        customer_key=req.customer_key,
        customer_alias=req.customer_alias,
        customer_phone_masked=req.customer_phone_masked,
        vendor_name=req.vendor_name,
        rating=req.rating,
        category=req.category,
        message=req.message,
        created_at=datetime.now(timezone.utc).isoformat(),
        is_synthetic=False,
    )
    saved = await asyncio.to_thread(store.save_feedback, fb)
    return {"feedback": saved.model_dump()}


@app.post("/api/feedback/{feedback_id}/reviewed")
async def review_feedback(feedback_id: str, x_operator_id: str | None = Header(default=None)):
    def _do():
        actor = _resolve_actor(x_operator_id)
        _require_role(actor, {"admin", "operator"})
        return store.mark_feedback_reviewed(feedback_id)

    try:
        updated = await asyncio.to_thread(_do)
        return {"feedback": updated.model_dump()}
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=404, detail="Feedback not found")


@app.patch("/api/items/{item_id}")
async def adjust_item(item_id: str, req: RestockItemRequest, x_operator_id: str | None = Header(default=None)):
    def _do():
        actor = _resolve_actor(x_operator_id)
        existing = store.get_item(item_id)
        if not existing:
            raise KeyError(item_id)
        actor_name = _require_role(actor, {"admin", "lala"}, vendor_id=existing.vendor_id)
        effective_price = req.price_pkr if req.price_pkr is not None else req.new_price_pkr
        updated = store.adjust_item(
            item_id,
            req.delta_available,
            req.set_available,
            effective_price,
        )
        store.log_audit(
            actor_name,
            "UPDATE_INVENTORY",
            item_id,
            {"delta_available": req.delta_available, "set_available": req.set_available, "price_pkr": effective_price},
        )
        return updated

    try:
        updated = await asyncio.to_thread(_do)
        return {"item": updated.model_dump()}
    except HTTPException:
        raise
    except KeyError:
        raise HTTPException(status_code=404, detail="Item not found")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/items/{item_id}")
async def delete_item(item_id: str, x_operator_id: str | None = Header(default=None)):
    def _do():
        actor = _resolve_actor(x_operator_id)
        existing = store.get_item(item_id)
        if not existing:
            raise KeyError(item_id)
        actor_name = _require_role(actor, {"admin", "lala"}, vendor_id=existing.vendor_id)
        store.delete_item(item_id)
        store.log_audit(actor_name, "DELETE_INVENTORY_ITEM", item_id, {"vendor_id": existing.vendor_id})

    try:
        await asyncio.to_thread(_do)
        return {"deleted": item_id}
    except KeyError:
        raise HTTPException(status_code=404, detail="Item not found")


@app.post("/api/policies")
async def create_policy(req: CreatePolicyRequest, x_operator_id: str | None = Header(default=None)):
    actor = await asyncio.to_thread(_resolve_actor, x_operator_id)
    actor_name = _require_role(actor, {"admin", "operator"})
    pol = PolicyChunk(
        policy_id=f"pol_{uuid.uuid4().hex[:6]}",
        vendor_id=req.vendor_id,
        visibility=req.visibility,
        title=req.title,
        content=req.content,
        tags=req.tags,
        updated_at=datetime.now(timezone.utc).isoformat(),
    )
    await asyncio.to_thread(store.put_policy, pol)
    await asyncio.to_thread(store.log_audit, actor_name, "ADD_RAG_POLICY", pol.policy_id, {"title": pol.title, "visibility": pol.visibility})
    return {"policy": pol.model_dump()}


@app.delete("/api/policies/{policy_id}")
async def delete_policy(policy_id: str, x_operator_id: str | None = Header(default=None)):
    actor = await asyncio.to_thread(_resolve_actor, x_operator_id)
    actor_name = _require_role(actor, {"admin", "operator"})
    await asyncio.to_thread(store.delete_policy, policy_id)
    await asyncio.to_thread(store.log_audit, actor_name, "DELETE_RAG_POLICY", policy_id, {})
    return {"deleted": policy_id}


@app.get("/api/rag/test")
async def test_rag(q: str, include_internal: bool = False):
    policies = await asyncio.to_thread(store.list_policies)
    hits = await asyncio.to_thread(rag_engine.retrieve, q, policies, 3, None, include_internal)
    return {
        "query": q,
        "hits": [{"policy": p.model_dump(), "score": s} for p, s in hits],
    }


@app.post("/api/zones")
async def create_zone(zone: Zone, x_operator_id: str | None = Header(default=None)):
    actor = await asyncio.to_thread(_resolve_actor, x_operator_id)
    actor_name = _require_role(actor, {"admin", "operator"})
    saved = await asyncio.to_thread(store.put_zone, zone)
    await asyncio.to_thread(store.log_audit, actor_name, "ADD_EXPANDABLE_ZONE", saved.zone_id, {"name": saved.name, "group": saved.region_group})
    return {"zone": saved.model_dump()}


@app.post("/api/batches/dispatch")
async def dispatch_proposed_batch(
    batch_id: str,
    req: DispatchBatchRequest,
    x_operator_id: str | None = Header(default=None),
):
    def _do():
        actor = _resolve_actor(x_operator_id)
        vendors = {v.vendor_id: v for v in store.list_vendors()}
        zones = {z.zone_id: z for z in store.list_zones()}
        items = {i.item_id: i for i in store.list_items()}
        orders = store.list_orders()

        proposed = compute_batches(orders, vendors, zones, items)
        target = next((b for b in proposed if b.batch_id == batch_id), None)
        if not target:
            raise KeyError("Proposed batch not found; state may have changed.")

        actor_name = _require_role(actor, {"admin", "operator", "lala"}, vendor_id=target.vendor_id)

        if req.vehicle_override or req.time_slot_override:
            target = recalculate_batch_for_override(
                target,
                req.vehicle_override,
                req.time_slot_override,
                vendors.get(target.vendor_id),
            )

        updates: dict[str, Any] = {"status": "DISPATCHED"}
        if req.assigned_rider:
            updates["assigned_rider"] = req.assigned_rider
        target = target.model_copy(update=updates)
        saved = store.save_batch_and_upload_s3(target, actor_name=actor_name)
        store.mark_orders_dispatched(saved.order_ids, saved.batch_id)
        return saved

    try:
        dispatched = await asyncio.to_thread(_do)
    except HTTPException:
        raise
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err))

    rider_wa = {"sent": False}
    if req.send_rider_whatsapp and req.rider_phone:
        digits = re.sub(r"\D", "", req.rider_phone)
        if digits.startswith("0"):
            digits = "92" + digits[1:]
        wa_target = digits if "@" in req.rider_phone else f"{digits}@c.us"
        rider_wa = await _send_whatsapp_message(wa_target, dispatched.rider_whatsapp_text)

    return {"batch": dispatched.model_dump(mode="json"), "rider_whatsapp": rider_wa}


@app.post("/api/batches/{batch_id}/stops/{order_id}/deliver")
async def deliver_batch_stop(batch_id: str, order_id: str, x_operator_id: str | None = Header(default=None)):
    try:
        actor = await asyncio.to_thread(_resolve_actor, x_operator_id)
        _require_role(actor, {"admin", "operator"})
        updated = await asyncio.to_thread(store.mark_batch_stop_delivered, batch_id, order_id)
        return {"batch": updated.model_dump(mode="json")}
    except HTTPException:
        raise
    except KeyError:
        raise HTTPException(status_code=404, detail="Batch not found")


DIST_DIR = ROOT_DIR / "frontend" / "dist"
if (DIST_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(DIST_DIR / "assets")), name="assets")


@app.get("/")
async def serve_spa_root():
    idx = DIST_DIR / "index.html"
    if idx.exists():
        return FileResponse(
            idx,
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
            },
        )
    return {"message": "Karobar Desk API running. Start Vite on :5173 or build frontend/dist."}
