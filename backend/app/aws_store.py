from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import boto3
from botocore.exceptions import ClientError

from app.config import settings
from app.models import (
    AuditEvent,
    DeliveryBatch,
    FeedbackItem,
    InventoryItem,
    OperatorProfile,
    OrderLineItem,
    OrderPublic,
    OrderStatus,
    PolicyChunk,
    Vendor,
    Zone,
)


def hash_password(password: str, salt: str | None = None) -> str:
    s = salt or secrets.token_hex(8)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), s.encode("utf-8"), 10000).hex()
    return f"{s}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash or "$" not in stored_hash:
        return False
    salt, expected = stored_hash.split("$", 1)
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 10000).hex()
    return hmac.compare_digest(actual, expected)


class InsufficientStockError(Exception):
    def __init__(self, item_name: str, requested: int, available: int) -> None:
        self.item_name = item_name
        self.requested = requested
        self.available = available
        super().__init__(f"Only {available} of '{item_name}' available (requested {requested}).")


def _to_dynamo(obj: Any) -> Any:
    if isinstance(obj, float):
        return Decimal(str(obj))
    if isinstance(obj, dict):
        return {k: _to_dynamo(v) for k, v in obj.items() if v is not None}
    if isinstance(obj, list):
        return [_to_dynamo(v) for v in obj]
    return obj


def _from_dynamo(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    if isinstance(obj, dict):
        return {k: _from_dynamo(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_from_dynamo(v) for v in obj]
    return obj


class AWSStore:
    def __init__(self) -> None:
        self.region = settings.aws_region
        self.prefix = settings.dynamodb_prefix
        self.bucket = settings.s3_bucket_name
        self.ddb = boto3.resource("dynamodb", region_name=self.region)
        self.ddb_client = boto3.client("dynamodb", region_name=self.region)
        self.s3 = boto3.client("s3", region_name=self.region)

        # Thread-safe snapshot cache to avoid repeated Sydney round-trips on polling
        self._cache_lock = threading.Lock()
        self._snapshot_cache: dict[str, Any] | None = None
        self._snapshot_ts: float = 0.0
        self._cache_ttl: float = 12.0

    def invalidate_cache(self) -> None:
        with self._cache_lock:
            self._snapshot_cache = None
            self._snapshot_ts = 0.0

    def get_cached_snapshot(self) -> dict[str, Any] | None:
        with self._cache_lock:
            if self._snapshot_cache is not None and (time.monotonic() - self._snapshot_ts) < self._cache_ttl:
                return self._snapshot_cache
        return None

    def set_cached_snapshot(self, snap: dict[str, Any]) -> None:
        with self._cache_lock:
            self._snapshot_cache = snap
            self._snapshot_ts = time.monotonic()

    def _tname(self, suffix: str) -> str:
        return f"{self.prefix}{suffix}"

    def _table(self, suffix: str):
        return self.ddb.Table(self._tname(suffix))

    def ensure_infrastructure(self) -> dict[str, Any]:
        table_defs = [
            ("operators", "operator_id"),
            ("vendors", "vendor_id"),
            ("zones", "zone_id"),
            ("items", "item_id"),
            ("policies", "policy_id"),
            ("orders", "order_id"),
            ("batches", "batch_id"),
            ("audit", "event_id"),
            ("feedback", "feedback_id"),
        ]
        existing = set(self.ddb_client.list_tables().get("TableNames", []))
        created_tables: list[str] = []
        for suffix, pk in table_defs:
            tname = self._tname(suffix)
            if tname not in existing:
                self.ddb_client.create_table(
                    TableName=tname,
                    KeySchema=[{"AttributeName": pk, "KeyType": "HASH"}],
                    AttributeDefinitions=[{"AttributeName": pk, "AttributeType": "S"}],
                    BillingMode="PAY_PER_REQUEST",
                )
                created_tables.append(tname)

        for tname in created_tables:
            waiter = self.ddb_client.get_waiter("table_exists")
            waiter.wait(TableName=tname)

        s3_created = False
        try:
            self.s3.head_bucket(Bucket=self.bucket)
        except ClientError:
            params: dict[str, Any] = {"Bucket": self.bucket}
            if self.region != "us-east-1":
                params["CreateBucketConfiguration"] = {"LocationConstraint": self.region}
            self.s3.create_bucket(**params)
            s3_created = True

        self.invalidate_cache()
        return {
            "region": self.region,
            "tables_created": created_tables,
            "tables_ready": [self._tname(s) for s, _ in table_defs],
            "s3_bucket": self.bucket,
            "s3_created": s3_created,
        }

    # --- Generic reads & parallel fetch ---
    def _scan_all(self, suffix: str) -> list[dict[str, Any]]:
        table = self._table(suffix)
        items: list[dict[str, Any]] = []
        resp = table.scan()
        items.extend(resp.get("Items", []))
        while "LastEvaluatedKey" in resp:
            resp = table.scan(ExclusiveStartKey=resp["LastEvaluatedKey"])
            items.extend(resp.get("Items", []))
        return [_from_dynamo(x) for x in items]

    def _safe_scan_all(self, suffix: str) -> list[dict[str, Any]]:
        try:
            return self._scan_all(suffix)
        except ClientError:
            return []

    def fetch_all_parallel(self) -> dict[str, Any]:
        with ThreadPoolExecutor(max_workers=9) as pool:
            f_ops = pool.submit(self._scan_all, "operators")
            f_zones = pool.submit(self._scan_all, "zones")
            f_vendors = pool.submit(self._scan_all, "vendors")
            f_items = pool.submit(self._scan_all, "items")
            f_policies = pool.submit(self._scan_all, "policies")
            f_orders = pool.submit(self._scan_all, "orders")
            f_batches = pool.submit(self._scan_all, "batches")
            f_audit = pool.submit(self._scan_all, "audit")
            f_feedback = pool.submit(self._safe_scan_all, "feedback")

            operators = []
            for x in f_ops.result():
                x.pop("password_hash", None)
                operators.append(OperatorProfile(**x))
            operators.sort(key=lambda o: o.operator_id)
            zones = sorted([Zone(**x) for x in f_zones.result()], key=lambda z: z.zone_id)
            vendors = sorted([Vendor(**x) for x in f_vendors.result()], key=lambda v: v.vendor_id)
            items = sorted([InventoryItem(**x) for x in f_items.result()], key=lambda i: (i.vendor_id, i.name))
            policies = sorted([PolicyChunk(**x) for x in f_policies.result()], key=lambda p: p.policy_id)

            raw_orders = f_orders.result()
            orders: list[OrderPublic] = []
            for r in raw_orders:
                r.pop("customer_raw_id", None)
                r.pop("customer_phone_raw", None)
                orders.append(OrderPublic(**r))
            orders.sort(key=lambda o: o.created_at, reverse=True)

            batches = sorted([DeliveryBatch(**x) for x in f_batches.result()], key=lambda b: b.created_at, reverse=True)
            audit = sorted([AuditEvent(**x) for x in f_audit.result()], key=lambda e: e.timestamp, reverse=True)[:40]
            feedback = sorted([FeedbackItem(**x) for x in f_feedback.result()], key=lambda f: f.created_at, reverse=True)

        return {
            "operators": operators,
            "zones": zones,
            "vendors": vendors,
            "items": items,
            "policies": policies,
            "orders": orders,
            "batches": batches,
            "audit": audit,
            "feedback": feedback,
        }

    def _clear_table(self, suffix: str, pk: str) -> None:
        table = self._table(suffix)
        rows = self._scan_all(suffix)
        if not rows:
            return
        with table.batch_writer() as bw:
            for r in rows:
                bw.delete_item(Key={pk: r[pk]})

    def seed_all(
        self,
        zones: list[Zone],
        vendors: list[Vendor],
        items: list[InventoryItem],
        policies: list[PolicyChunk],
        orders: list[OrderPublic],
        operators: list[dict[str, Any]] | list[OperatorProfile] | None = None,
        reset: bool = False,
    ) -> dict[str, int]:
        if reset:
            for suffix, pk in [
                ("zones", "zone_id"),
                ("vendors", "vendor_id"),
                ("items", "item_id"),
                ("policies", "policy_id"),
                ("orders", "order_id"),
                ("batches", "batch_id"),
                ("audit", "event_id"),
                ("feedback", "feedback_id"),
                ("operators", "operator_id"),
            ]:
                self._clear_table(suffix, pk)

        if operators:
            existing_ops = self._scan_all("operators")
            # Also clean legacy op_3 (Ibrahim) or pre-auth operator rows lacking password_hash
            legacy_no_auth = any(not o.get("password_hash") or o.get("operator_id") == "op_3" for o in existing_ops)
            existing_ids = {o.get("operator_id") for o in existing_ops}
            if reset or not existing_ops or legacy_no_auth:
                if legacy_no_auth and not reset:
                    self._clear_table("operators", "operator_id")
                with self._table("operators").batch_writer() as bw:
                    for op in operators:
                        row = op if isinstance(op, dict) else op.model_dump()
                        if not row.get("password_hash"):
                            default_pw = "1234"
                            row["password_hash"] = hash_password(default_pw)
                        bw.put_item(Item=_to_dynamo(row))
            else:
                with self._table("operators").batch_writer() as bw:
                    for op in operators:
                        row = op if isinstance(op, dict) else op.model_dump()
                        if row.get("operator_id") not in existing_ids:
                            if not row.get("password_hash"):
                                row["password_hash"] = hash_password("1234")
                            bw.put_item(Item=_to_dynamo(row))

        if reset or not self._scan_all("zones"):
            with self._table("zones").batch_writer() as bw:
                for z in zones:
                    bw.put_item(Item=_to_dynamo(z.model_dump()))

        if reset or not self._scan_all("vendors"):
            with self._table("vendors").batch_writer() as bw:
                for v in vendors:
                    bw.put_item(Item=_to_dynamo(v.model_dump()))

        if reset or not self._scan_all("items"):
            with self._table("items").batch_writer() as bw:
                for i in items:
                    bw.put_item(Item=_to_dynamo(i.model_dump()))

        if reset or not self._scan_all("policies"):
            with self._table("policies").batch_writer() as bw:
                for p in policies:
                    bw.put_item(Item=_to_dynamo(p.model_dump()))

        if reset or not self._scan_all("orders"):
            with self._table("orders").batch_writer() as bw:
                for o in orders:
                    data = o.model_dump(mode="json")
                    data["customer_raw_id"] = "simulator"
                    bw.put_item(Item=_to_dynamo(data))

        self.log_audit(
            actor="SYSTEM",
            action="RESET_SYNTHETIC_DEMO" if reset else "SEED_CHECK",
            target_id="ALL",
            details={"items": len(items), "vendors": len(vendors), "zones": len(zones)},
        )
        self.invalidate_cache()
        return {
            "zones": len(zones),
            "vendors": len(vendors),
            "items": len(items),
            "policies": len(policies),
            "orders": len(orders),
        }

    # --- Operators & Exclusive Task Assignment ---
    def _strip_op_secret(self, raw: dict[str, Any]) -> OperatorProfile:
        clean = dict(raw)
        clean.pop("password_hash", None)
        return OperatorProfile(**clean)

    def list_operators(self) -> list[OperatorProfile]:
        try:
            return sorted([self._strip_op_secret(x) for x in self._scan_all("operators")], key=lambda o: o.operator_id)
        except ClientError:
            return []

    def get_operator_raw(self, operator_id: str) -> dict[str, Any] | None:
        resp = self._table("operators").get_item(Key={"operator_id": operator_id})
        raw = resp.get("Item")
        return _from_dynamo(raw) if raw else None

    def verify_operator_login(self, username_or_name: str, password: str) -> OperatorProfile:
        ident = (username_or_name or "").strip().lower()
        if not ident or not password:
            raise ValueError("Username and password are required.")
        rows = self._scan_all("operators")
        matched: dict[str, Any] | None = None
        for r in rows:
            uname = (r.get("username") or "").strip().lower()
            name = (r.get("name") or "").strip().lower()
            if ident in {uname, name, (r.get("operator_id") or "").lower()}:
                matched = r
                break
        if not matched:
            raise ValueError("Invalid username or password.")
        stored_hash = matched.get("password_hash", "")
        if not verify_password(password, stored_hash):
            raise ValueError("Invalid username or password.")
        now_iso = datetime.now(timezone.utc).isoformat()
        matched["last_active_at"] = now_iso
        self._table("operators").put_item(Item=_to_dynamo(matched))
        self.invalidate_cache()
        self.log_audit("SYSTEM", "OPERATOR_LOGIN", matched["operator_id"], {"username": matched.get("username", "")})
        return self._strip_op_secret(matched)

    def create_operator_account(
        self,
        username: str,
        name: str,
        password: str,
        role: str = "Operator",
        admin_operator_id: str | None = None,
        assigned_vendor_id: str | None = None,
    ) -> OperatorProfile:
        if admin_operator_id:
            admin_row = self.get_operator_raw(admin_operator_id)
            if not admin_row or (admin_row.get("role") or "").lower() != "admin":
                raise PermissionError("Only an Admin operator can create new operator accounts.")
        clean_user = username.strip().lower()
        clean_name = name.strip()
        if not clean_user or not clean_name or len(password) < 4:
            raise ValueError("Username, display name, and password (4+ chars) are required.")
        for r in self._scan_all("operators"):
            if (r.get("username") or "").strip().lower() == clean_user:
                raise ValueError(f"Username '{clean_user}' already exists.")

        role_low = (role or "operator").strip().lower()
        if role_low == "admin":
            norm_role = "Admin"
        elif role_low == "lala":
            norm_role = "Lala"
        else:
            norm_role = "Operator"

        vendor_id_out: str | None = None
        vendor_name_out: str | None = None
        if norm_role == "Lala":
            if not assigned_vendor_id:
                raise ValueError("A Lala sub-operator must be assigned to one store/vendor.")
            vendors = {v.vendor_id: v for v in self.list_vendors()}
            if assigned_vendor_id not in vendors:
                raise ValueError("Selected vendor was not found.")
            vendor_id_out = assigned_vendor_id
            vendor_name_out = vendors[assigned_vendor_id].name

        now_iso = datetime.now(timezone.utc).isoformat()
        record = {
            "operator_id": f"op_{uuid.uuid4().hex[:6]}",
            "username": clean_user,
            "name": clean_name,
            "role": norm_role,
            "assigned_vendor_id": vendor_id_out,
            "assigned_vendor_name": vendor_name_out,
            "password_hash": hash_password(password),
            "last_active_at": now_iso,
            "created_at": now_iso,
        }
        self._table("operators").put_item(Item=_to_dynamo(record))
        self.log_audit(
            admin_operator_id or "ADMIN",
            "OPERATOR_CREATED",
            record["operator_id"],
            {"username": clean_user, "role": record["role"], "assigned_vendor_id": vendor_id_out},
        )
        self.invalidate_cache()
        return self._strip_op_secret(record)

    def delete_operator(self, operator_id: str, admin_operator_id: str | None = None) -> None:
        if admin_operator_id:
            admin_row = self.get_operator_raw(admin_operator_id)
            if not admin_row or (admin_row.get("role") or "").lower() != "admin":
                raise PermissionError("Only an Admin operator can remove operator accounts.")
        if admin_operator_id and operator_id == admin_operator_id:
            raise ValueError("Cannot delete the currently logged-in Admin account.")
        target = self.get_operator_raw(operator_id)
        if not target:
            raise KeyError(operator_id)
        self._table("operators").delete_item(Key={"operator_id": operator_id})
        self.log_audit(admin_operator_id or "ADMIN", "OPERATOR_DELETED", operator_id, {"username": target.get("username", "")})
        self.invalidate_cache()

    def change_operator_password(self, operator_id: str, current_password: str, new_password: str) -> OperatorProfile:
        row = self.get_operator_raw(operator_id)
        if not row:
            raise KeyError("Operator account not found.")
        if not verify_password(current_password, row.get("password_hash", "")):
            raise ValueError("Current password is incorrect.")
        if len(new_password or "") < 4:
            raise ValueError("New password must be at least 4 characters.")
        row["password_hash"] = hash_password(new_password)
        row["last_active_at"] = datetime.now(timezone.utc).isoformat()
        self._table("operators").put_item(Item=_to_dynamo(row))
        self.log_audit(row.get("name") or operator_id, "PASSWORD_CHANGED", operator_id, {"username": row.get("username", "")})
        self.invalidate_cache()
        return self._strip_op_secret(row)

    def upsert_operator(self, name: str, role: str = "Operator") -> OperatorProfile:
        clean_name = name.strip()
        existing = self._scan_all("operators")
        for r in existing:
            if (r.get("name") or "").lower() == clean_name.lower():
                r["last_active_at"] = datetime.now(timezone.utc).isoformat()
                self._table("operators").put_item(Item=_to_dynamo(r))
                self.invalidate_cache()
                return self._strip_op_secret(r)
        raise PermissionError("New operator accounts must be created by an Admin.")

    def touch_operator(self, operator_id: str) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        try:
            self._table("operators").update_item(
                Key={"operator_id": operator_id},
                UpdateExpression="SET last_active_at = :now",
                ConditionExpression="attribute_exists(operator_id)",
                ExpressionAttributeValues={":now": now_iso},
            )
        except ClientError:
            pass

    def pick_next_operator(self) -> tuple[str, str]:
        all_ops = self.list_operators()
        ops = [o for o in all_ops if (o.role or "").lower() != "lala"] or all_ops
        if not ops:
            return "op_1", "Operator 1 (Admin)"
        # Balance load by fewest current pending tasks assigned
        orders = self.list_orders()
        pending_counts: dict[str, int] = {op.operator_id: 0 for op in ops}
        for o in orders:
            if o.status in {OrderStatus.PENDING_APPROVAL, OrderStatus.NEEDS_INFO} and o.assigned_operator_id in pending_counts:
                pending_counts[o.assigned_operator_id] += 1
        chosen = min(ops, key=lambda op: (pending_counts[op.operator_id], op.operator_id))
        return chosen.operator_id, chosen.name

    def claim_order(self, order_id: str, operator_id: str, operator_name: str) -> OrderPublic:
        now_iso = datetime.now(timezone.utc).isoformat()
        self._table("orders").update_item(
            Key={"order_id": order_id},
            UpdateExpression="SET assigned_operator_id = :oid, assigned_operator_name = :oname, updated_at = :now",
            ConditionExpression="attribute_exists(order_id)",
            ExpressionAttributeValues={":oid": operator_id, ":oname": operator_name, ":now": now_iso},
        )
        self.log_audit(operator_name, "CLAIM_TASK", order_id, {"operator_id": operator_id})
        self.invalidate_cache()
        found = self.get_order_with_raw_id(order_id)
        if not found:
            raise KeyError(order_id)
        return found[0]

    # --- Zones / Vendors / Items / Policies ---
    def list_zones(self) -> list[Zone]:
        return sorted([Zone(**x) for x in self._scan_all("zones")], key=lambda z: z.zone_id)

    def put_zone(self, zone: Zone) -> Zone:
        self._table("zones").put_item(Item=_to_dynamo(zone.model_dump()))
        self.invalidate_cache()
        return zone

    def list_vendors(self) -> list[Vendor]:
        return sorted([Vendor(**x) for x in self._scan_all("vendors")], key=lambda v: v.vendor_id)

    def put_vendor(self, vendor: Vendor) -> Vendor:
        self._table("vendors").put_item(Item=_to_dynamo(vendor.model_dump()))
        self.invalidate_cache()
        return vendor

    def list_items(self) -> list[InventoryItem]:
        return sorted([InventoryItem(**x) for x in self._scan_all("items")], key=lambda i: (i.vendor_id, i.name))

    def get_item(self, item_id: str) -> InventoryItem | None:
        resp = self._table("items").get_item(Key={"item_id": item_id})
        raw = resp.get("Item")
        return InventoryItem(**_from_dynamo(raw)) if raw else None

    def put_item(self, item: InventoryItem) -> InventoryItem:
        self._table("items").put_item(Item=_to_dynamo(item.model_dump()))
        self.invalidate_cache()
        return item

    def adjust_item(
        self,
        item_id: str,
        delta_available: int | None = None,
        set_available: int | None = None,
        new_price_pkr: int | None = None,
    ) -> InventoryItem:
        table = self._table("items")
        expr_parts: list[str] = []
        vals: dict[str, Any] = {}
        cond = "attribute_exists(item_id)"
        if set_available is not None:
            if set_available < 0:
                raise ValueError("stock_available cannot be negative.")
            expr_parts.append("stock_available = :sa")
            vals[":sa"] = int(set_available)
        elif delta_available is not None:
            expr_parts.append("stock_available = stock_available + :d")
            vals[":d"] = int(delta_available)
            if delta_available < 0:
                cond += " AND stock_available >= :min_avail"
                vals[":min_avail"] = abs(int(delta_available))
        if new_price_pkr is not None:
            if new_price_pkr < 0:
                raise ValueError("price_pkr cannot be negative.")
            expr_parts.append("price_pkr = :p")
            vals[":p"] = int(new_price_pkr)
        if not expr_parts:
            found = self.get_item(item_id)
            if not found:
                raise KeyError(item_id)
            return found

        resp = table.update_item(
            Key={"item_id": item_id},
            UpdateExpression="SET " + ", ".join(expr_parts),
            ConditionExpression=cond,
            ExpressionAttributeValues=vals,
            ReturnValues="ALL_NEW",
        )
        self.invalidate_cache()
        return InventoryItem(**_from_dynamo(resp["Attributes"]))

    def delete_item(self, item_id: str) -> None:
        self._table("items").delete_item(Key={"item_id": item_id})
        self.invalidate_cache()

    def list_policies(self) -> list[PolicyChunk]:
        return sorted([PolicyChunk(**x) for x in self._scan_all("policies")], key=lambda p: p.policy_id)

    def put_policy(self, policy: PolicyChunk) -> PolicyChunk:
        self._table("policies").put_item(Item=_to_dynamo(policy.model_dump()))
        self.invalidate_cache()
        return policy

    def delete_policy(self, policy_id: str) -> None:
        self._table("policies").delete_item(Key={"policy_id": policy_id})
        self.invalidate_cache()

    # --- Atomic Temp Hold Engine ---
    def reserve_items_atomic(self, line_items: list[OrderLineItem]) -> None:
        table = self._table("items")
        reserved_so_far: list[OrderLineItem] = []
        try:
            for li in line_items:
                try:
                    table.update_item(
                        Key={"item_id": li.item_id},
                        UpdateExpression="SET stock_available = stock_available - :q, stock_reserved = stock_reserved + :q",
                        ConditionExpression="stock_available >= :q",
                        ExpressionAttributeValues={":q": li.quantity},
                    )
                    reserved_so_far.append(li)
                except ClientError as err:
                    if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
                        current = self.get_item(li.item_id)
                        avail = current.stock_available if current else 0
                        raise InsufficientStockError(li.item_name, li.quantity, avail)
                    raise
        except Exception:
            for prev in reserved_so_far:
                try:
                    table.update_item(
                        Key={"item_id": prev.item_id},
                        UpdateExpression="SET stock_available = stock_available + :q, stock_reserved = stock_reserved - :q",
                        ConditionExpression="stock_reserved >= :q",
                        ExpressionAttributeValues={":q": prev.quantity},
                    )
                except ClientError:
                    pass
            raise
        finally:
            self.invalidate_cache()

    def _confirm_line_items(self, line_items: list[OrderLineItem]) -> None:
        table = self._table("items")
        for li in line_items:
            try:
                table.update_item(
                    Key={"item_id": li.item_id},
                    UpdateExpression="SET stock_reserved = stock_reserved - :q, stock_confirmed = stock_confirmed + :q",
                    ConditionExpression="stock_reserved >= :q",
                    ExpressionAttributeValues={":q": li.quantity},
                )
            except ClientError:
                pass
        self.invalidate_cache()

    def _complete_line_items(self, line_items: list[OrderLineItem]) -> None:
        table = self._table("items")
        for li in line_items:
            try:
                table.update_item(
                    Key={"item_id": li.item_id},
                    UpdateExpression="SET stock_confirmed = stock_confirmed - :q",
                    ConditionExpression="stock_confirmed >= :q",
                    ExpressionAttributeValues={":q": li.quantity},
                )
            except ClientError:
                pass
        self.invalidate_cache()

    def _release_line_items(self, line_items: list[OrderLineItem]) -> None:
        table = self._table("items")
        for li in line_items:
            try:
                table.update_item(
                    Key={"item_id": li.item_id},
                    UpdateExpression="SET stock_available = stock_available + :q, stock_reserved = stock_reserved - :q",
                    ConditionExpression="stock_reserved >= :q",
                    ExpressionAttributeValues={":q": li.quantity},
                )
            except ClientError:
                pass
        self.invalidate_cache()

    # --- Orders & Customer Contact Resolution ---
    def save_order(
        self,
        order: OrderPublic,
        customer_raw_id: str = "simulator",
        customer_phone_raw: str | None = None,
    ) -> OrderPublic:
        payload = order.model_dump(mode="json")
        payload["customer_raw_id"] = customer_raw_id
        if customer_phone_raw:
            payload["customer_phone_raw"] = customer_phone_raw
        self._table("orders").put_item(Item=_to_dynamo(payload))
        self.invalidate_cache()
        return order

    def get_order_with_raw_id(self, order_id: str) -> tuple[OrderPublic, str] | None:
        resp = self._table("orders").get_item(Key={"order_id": order_id})
        raw = resp.get("Item")
        if not raw:
            return None
        clean = _from_dynamo(raw)
        raw_id = clean.pop("customer_raw_id", "simulator")
        clean.pop("customer_phone_raw", None)
        return OrderPublic(**clean), raw_id

    def get_customer_raw_id(self, customer_key: str) -> tuple[str, str, str | None] | None:
        for r in self._scan_all("orders"):
            if r.get("customer_key") == customer_key and r.get("customer_raw_id"):
                return r["customer_raw_id"], r.get("customer_alias", customer_key), r.get("customer_phone_raw")
        return None

    def list_orders(self) -> list[OrderPublic]:
        rows = self._scan_all("orders")
        orders: list[OrderPublic] = []
        for r in rows:
            r.pop("customer_raw_id", None)
            r.pop("customer_phone_raw", None)
            orders.append(OrderPublic(**r))
        return sorted(orders, key=lambda o: o.created_at, reverse=True)

    def approve_order(
        self,
        order_id: str,
        edited_reply: str | None = None,
        requested_slot: str | None = None,
        drop_zone_id: str | None = None,
        drop_zone_name: str | None = None,
        override_subtotal_pkr: int | None = None,
        operator_note: str = "",
        operator_name: str = "OPERATOR",
    ) -> tuple[OrderPublic, str]:
        found = self.get_order_with_raw_id(order_id)
        if not found:
            raise KeyError(order_id)
        order, raw_id = found
        now_iso = datetime.now(timezone.utc).isoformat()

        try:
            self._table("orders").update_item(
                Key={"order_id": order_id},
                UpdateExpression=(
                    "SET #st = :approved, updated_at = :now, operator_note = :note, "
                    "ai_reply_draft = :reply, requested_slot = :slot, "
                    "drop_zone_id = :zid, drop_zone_name = :zname, subtotal_pkr = :sub "
                    "REMOVE hold_expires_at"
                ),
                ConditionExpression="#st IN (:p, :n)",
                ExpressionAttributeNames={"#st": "status"},
                ExpressionAttributeValues=_to_dynamo(
                    {
                        ":approved": OrderStatus.APPROVED.value,
                        ":p": OrderStatus.PENDING_APPROVAL.value,
                        ":n": OrderStatus.NEEDS_INFO.value,
                        ":now": now_iso,
                        ":note": operator_note,
                        ":reply": edited_reply if edited_reply is not None else order.ai_reply_draft,
                        ":slot": requested_slot or order.requested_slot,
                        ":zid": drop_zone_id or order.drop_zone_id,
                        ":zname": drop_zone_name or order.drop_zone_name,
                        ":sub": override_subtotal_pkr if override_subtotal_pkr is not None else order.subtotal_pkr,
                    }
                ),
            )
        except ClientError as err:
            if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise ValueError(f"Order {order_id} is already {order.status.value}")
            raise

        self._confirm_line_items(order.items)
        updated, raw_id = self.get_order_with_raw_id(order_id)  # type: ignore[misc]
        self.log_audit(operator_name or "OPERATOR", "APPROVE_ORDER", order_id, {"slot": updated.requested_slot, "subtotal": updated.subtotal_pkr})
        self.invalidate_cache()
        return updated, raw_id

    def reject_or_expire_order(
        self,
        order_id: str,
        target_status: OrderStatus,
        reason: str,
        edited_reply: str | None = None,
        operator_name: str = "OPERATOR",
    ) -> tuple[OrderPublic, str] | None:
        found = self.get_order_with_raw_id(order_id)
        if not found:
            return None
        order, raw_id = found
        now_iso = datetime.now(timezone.utc).isoformat()
        try:
            self._table("orders").update_item(
                Key={"order_id": order_id},
                UpdateExpression=(
                    "SET #st = :target, updated_at = :now, rejection_reason = :reason, ai_reply_draft = :reply "
                    "REMOVE hold_expires_at"
                ),
                ConditionExpression="#st IN (:p, :n)",
                ExpressionAttributeNames={"#st": "status"},
                ExpressionAttributeValues=_to_dynamo(
                    {
                        ":target": target_status.value,
                        ":p": OrderStatus.PENDING_APPROVAL.value,
                        ":n": OrderStatus.NEEDS_INFO.value,
                        ":now": now_iso,
                        ":reason": reason,
                        ":reply": edited_reply if edited_reply is not None else order.ai_reply_draft,
                    }
                ),
            )
        except ClientError as err:
            if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return None
            raise

        self._release_line_items(order.items)
        updated, raw_id = self.get_order_with_raw_id(order_id)  # type: ignore[misc]
        actor = "EXPIRY_SWEEPER" if target_status == OrderStatus.EXPIRED else (operator_name or "OPERATOR")
        self.log_audit(actor, f"{target_status.value}_HOLD_RELEASED", order_id, {"reason": reason})
        self.invalidate_cache()
        return updated, raw_id

    def expire_stale_holds(self, existing_orders: list[OrderPublic] | None = None) -> list[OrderPublic]:
        now = datetime.now(timezone.utc)
        orders_to_check = existing_orders if existing_orders is not None else self.list_orders()
        expired: list[OrderPublic] = []
        for order in orders_to_check:
            if order.status in {OrderStatus.PENDING_APPROVAL, OrderStatus.NEEDS_INFO} and order.hold_expires_at:
                try:
                    exp_dt = datetime.fromisoformat(order.hold_expires_at)
                    if exp_dt <= now:
                        res = self.reject_or_expire_order(
                            order.order_id,
                            OrderStatus.EXPIRED,
                            "10-minute temporary hold expired; stock released automatically.",
                        )
                        if res:
                            expired.append(res[0])
                except ValueError:
                    pass
        return expired

    def mark_orders_dispatched(self, order_ids: list[str], batch_id: str) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        for oid in order_ids:
            self._table("orders").update_item(
                Key={"order_id": oid},
                UpdateExpression="SET #st = :d, batch_id = :b, updated_at = :now",
                ExpressionAttributeNames={"#st": "status"},
                ExpressionAttributeValues={
                    ":d": OrderStatus.DISPATCHED.value,
                    ":b": batch_id,
                    ":now": now_iso,
                },
            )
        self.invalidate_cache()

    def mark_batch_stop_delivered(self, batch_id: str, order_id: str) -> DeliveryBatch:
        resp = self._table("batches").get_item(Key={"batch_id": batch_id})
        raw = resp.get("Item")
        if not raw:
            raise KeyError(batch_id)
        batch = DeliveryBatch(**_from_dynamo(raw))
        updated_stops = [
            s.model_copy(update={"delivered": True}) if s.order_id == order_id else s
            for s in batch.stops
        ]
        all_done = all(s.delivered for s in updated_stops)
        updated_batch = batch.model_copy(
            update={
                "stops": updated_stops,
                "status": "COMPLETED" if all_done else "DISPATCHED",
            }
        )
        self._table("batches").put_item(Item=_to_dynamo(updated_batch.model_dump(mode="json")))
        found_ord = self.get_order_with_raw_id(order_id)
        if found_ord and found_ord[0].status != OrderStatus.DELIVERED:
            self._complete_line_items(found_ord[0].items)
        now_iso = datetime.now(timezone.utc).isoformat()
        self._table("orders").update_item(
            Key={"order_id": order_id},
            UpdateExpression="SET #st = :deliv, updated_at = :now",
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={":deliv": OrderStatus.DELIVERED.value, ":now": now_iso},
        )
        self.log_audit("RIDER", "STOP_DELIVERED", order_id, {"batch_id": batch_id, "batch_completed": all_done})
        self.invalidate_cache()
        return updated_batch

    # --- Batches & S3 Manifests ---
    def list_batches(self) -> list[DeliveryBatch]:
        return sorted([DeliveryBatch(**x) for x in self._scan_all("batches")], key=lambda b: b.created_at, reverse=True)

    def save_batch_and_upload_s3(self, batch: DeliveryBatch, actor_name: str = "OPERATOR") -> DeliveryBatch:
        json_key = f"manifests/{batch.batch_id}.json"
        txt_key = f"manifests/{batch.batch_id}.txt"
        self.s3.put_object(
            Bucket=self.bucket,
            Key=json_key,
            Body=json.dumps(batch.model_dump(mode="json"), indent=2).encode("utf-8"),
            ContentType="application/json",
        )
        self.s3.put_object(
            Bucket=self.bucket,
            Key=txt_key,
            Body=batch.rider_whatsapp_text.encode("utf-8"),
            ContentType="text/plain; charset=utf-8",
        )
        presigned = self.s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": txt_key},
            ExpiresIn=7 * 24 * 3600,
        )
        enriched = batch.model_copy(update={"s3_manifest_key": txt_key, "s3_manifest_url": presigned})
        self._table("batches").put_item(Item=_to_dynamo(enriched.model_dump(mode="json")))
        self.log_audit(
            actor_name or "OPERATOR",
            "DISPATCH_BATCH_TO_S3",
            batch.batch_id,
            {"vehicle": batch.vehicle_type.value, "orders": len(batch.order_ids), "savings_pkr": batch.savings_pkr, "s3_key": txt_key},
        )
        self.invalidate_cache()
        return enriched

    # --- Audit Log & Feedback ---
    def save_feedback(self, fb: FeedbackItem) -> FeedbackItem:
        self._table("feedback").put_item(Item=_to_dynamo(fb.model_dump()))
        self.log_audit("CUSTOMER", "SUBMIT_FEEDBACK", fb.feedback_id, {"vendor": fb.vendor_name, "category": fb.category})
        self.invalidate_cache()
        return fb

    def list_feedback(self, limit: int = 100) -> list[FeedbackItem]:
        rows = [FeedbackItem(**x) for x in self._safe_scan_all("feedback")]
        rows.sort(key=lambda f: f.created_at, reverse=True)
        return rows[:limit]

    def mark_feedback_reviewed(self, feedback_id: str) -> FeedbackItem:
        resp = self._table("feedback").update_item(
            Key={"feedback_id": feedback_id},
            UpdateExpression="SET #st = :r",
            ConditionExpression="attribute_exists(feedback_id)",
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={":r": "REVIEWED"},
            ReturnValues="ALL_NEW",
        )
        self.invalidate_cache()
        return FeedbackItem(**_from_dynamo(resp["Attributes"]))

    def log_audit(self, actor: str, action: str, target_id: str, details: dict[str, Any] | None = None) -> AuditEvent:
        evt = AuditEvent(
            event_id=f"EVT-{uuid.uuid4().hex[:8].upper()}",
            timestamp=datetime.now(timezone.utc).isoformat(),
            actor=actor,
            action=action,
            target_id=target_id,
            details=details or {},
        )
        self._table("audit").put_item(Item=_to_dynamo(evt.model_dump()))
        return evt

    def list_audit(self, limit: int = 40) -> list[AuditEvent]:
        events = [AuditEvent(**x) for x in self._scan_all("audit")]
        events.sort(key=lambda e: e.timestamp, reverse=True)
        return events[:limit]


store = AWSStore()
