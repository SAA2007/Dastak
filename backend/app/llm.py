from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
import json
import math
import re
import threading
import uuid
from typing import Any

import boto3
import httpx

from app.aws_store import InsufficientStockError, store
from app.batcher import calculate_delivery_fee_pkr, pick_vehicle
from app.config import settings
from app.models import FeedbackItem, InventoryItem, OrderLineItem, OrderPublic, OrderStatus, PolicyChunk, Vendor, Zone
from app.rag import rag_engine

SLOTS_30MIN = [
    "Express Now (~20m)",
    "12:00 AM", "12:30 AM", "1:00 AM", "1:30 AM", "2:00 AM", "2:30 AM",
    "3:00 AM", "3:30 AM", "4:00 AM", "4:30 AM", "5:00 AM", "5:30 AM",
    "6:00 AM", "6:30 AM", "7:00 AM", "7:30 AM", "8:00 AM", "8:30 AM",
    "9:00 AM", "9:30 AM", "10:00 AM", "10:30 AM", "11:00 AM", "11:30 AM",
    "12:00 PM", "12:30 PM", "1:00 PM", "1:30 PM", "2:00 PM", "2:30 PM",
    "3:00 PM", "3:30 PM", "4:00 PM", "4:30 PM", "5:00 PM", "5:30 PM",
    "6:00 PM", "6:30 PM", "7:00 PM", "7:30 PM", "8:00 PM", "8:30 PM",
    "9:00 PM", "9:30 PM", "10:00 PM", "10:30 PM", "11:00 PM", "11:30 PM",
]


def next_30m_slot_pkt() -> str:
    now_pkt = datetime.now(timezone.utc) + timedelta(hours=5)
    add_mins = 30 - (now_pkt.minute % 30)
    nxt = (now_pkt + timedelta(minutes=add_mins)).replace(second=0, microsecond=0)
    hr12 = nxt.hour % 12 or 12
    mer = "AM" if nxt.hour < 12 else "PM"
    cand = f"{hr12}:{nxt.minute:02d} {mer}"
    return cand if cand in SLOTS_30MIN else "Express Now (~20m)"


def normalize_slot(raw_slot: str | None, raw_message: str = "") -> str:
    if raw_slot in SLOTS_30MIN:
        return raw_slot
    for source in (raw_slot or "", raw_message):
        low = source.lower().strip()
        if not low or low == "n/a":
            continue
        if any(w in low for w in ["express", "urgent", "asap", "abhi", "jaldi", "now"]):
            return "Express Now (~20m)"
        # Match HH:MM (am/pm) or HH pm/am/baje
        m = re.search(r"\b(1[0-2]|[1-9])(?::(00|30))?\s*(am|pm|baje)?\b", low)
        if m:
            hr = int(m.group(1))
            mins = m.group(2) or "00"
            ampm = m.group(3)
            if ampm == "am":
                mer = "AM"
            elif ampm == "pm":
                mer = "PM"
            else:
                # Campus heuristic: 1-2 & 12 = AM (late night), 8-11 with breakfast -> AM else PM
                if hr in (8, 9, 10, 11) and any(w in low for w in ["morning", "subah", "breakfast", "nashta"]):
                    mer = "AM"
                else:
                    mer = "AM" if hr in (12, 1, 2) else "PM"
            cand = f"{hr}:{mins} {mer}"
            if cand in SLOTS_30MIN:
                return cand
        if "breakfast" in low or "nashta" in low or "morning" in low or "subah" in low:
            return "9:30 AM"
        if "midnight" in low or "aadhi raat" in low:
            return "12:00 AM"
        if "evening" in low or "shaam" in low:
            return "7:30 PM"
        if "night" in low or "raat" in low:
            return "10:00 PM"
    return "N/A"


ZONE_PATTERNS: list[tuple[str, list[str]]] = [
    ("FRESHERS_HOSTELS", [r"hostel\s*(?:11|12)\b", r"\bh[- ]?(?:11|12)\b", r"fresher"]),
    ("GIRLS_HOSTELS_MC", [r"girls?\s*hostel", r"hostel\s*13\b", r"\bh[- ]?13\b", r"\bgh\b", r"medical\s*cent", r"\bmc\b"]),
    ("SENIOR_HOSTELS", [r"hostel\s*(?:[1-9]|10)\b", r"\bh[- ]?(?:[1-9]|10)\b", r"senior\s*hostel", r"\bmess\b"]),
    ("SPORTS_COMPLEX", [r"sports\s*complex", r"tennis", r"\bcourt", r"cricket\s*ground"]),
    ("BB_INCUBATION", [r"incubation", r"brabers", r"\bbb\b", r"\boric\b"]),
    ("DEPT_WING_2", [r"\bfbs\b", r"\bfcse\b", r"\bfes\b", r"\bacb\b", r"wing\s*2", r"department\s*wing\s*2", r"new\s*academic"]),
    ("DEPT_WING_1", [r"\bfme\b", r"\bfmce\b", r"wing\s*1", r"department\s*wing\s*1", r"material", r"mechanical"]),
    ("AUDITORIUM_CAFE", [r"auditorium", r"clock\s*tower"]),
    ("FACULTY_CLUB", [r"faculty\s*club", r"faculty", r"guest\s*house"]),
    ("ADMIN_MAIN_GATE", [r"admin", r"main\s*gate", r"entrance", r"checkpost"]),
]


def detect_explicit_zone_id(raw_message: str, valid_dest_ids: set[str]) -> str | None:
    low = raw_message.lower().strip()
    for zid, pats in ZONE_PATTERNS:
        if zid in valid_dest_ids:
            for pat in pats:
                if re.search(pat, low):
                    return zid
    # Allow bare hostel number ONLY when the entire text is a hostel number (e.g. "12" or "13")
    m = re.fullmatch(r"#?(?:hostel|h)?\s*([1-9]|1[0-3])", low)
    if m:
        num = int(m.group(1))
        if num in (11, 12) and "FRESHERS_HOSTELS" in valid_dest_ids:
            return "FRESHERS_HOSTELS"
        if num == 13 and "GIRLS_HOSTELS_MC" in valid_dest_ids:
            return "GIRLS_HOSTELS_MC"
        if 1 <= num <= 10 and "SENIOR_HOSTELS" in valid_dest_ids:
            return "SENIOR_HOSTELS"
    return None


def normalize_zone_id(raw_zone_id: str | None, raw_message: str, valid_dest_ids: set[str]) -> str:
    explicit = detect_explicit_zone_id(raw_message, valid_dest_ids)
    if explicit:
        return explicit
    if raw_zone_id and raw_zone_id in valid_dest_ids:
        return raw_zone_id
    return "N/A"


_INTERNAL_TAG_RE = re.compile(
    r"\[(?:INTERNAL_[^\]]+|HYBRID_FSM_STATE:[^\]]+|ORDER_SUBMITTED_BOUNDARY:[^\]]+|TARGET_LANGUAGE:[^\]]+|LANGUAGE_RULE:[^\]]+)\]",
    re.IGNORECASE,
)

_ROMAN_URDU_WORDS = {
    "hai", "hain", "kya", "kia", "bhej", "bhejo", "bhejna", "dein", "chahiye", "chahye", "chahie",
    "karo", "kardo", "krdo", "karna", "krna", "kitne", "kitna", "kidhar", "kahan", "konsa", "konsi",
    "kaun", "kaunsi", "nhi", "nahi", "nai", "milti", "milta", "milega", "milegi", "mile", "baichte",
    "baichtr", "bechte", "mangwa", "bhai", "yaar", "aap", "tum", "log", "shukriya", "assalam",
    "walaikum", "abhi", "jaldi", "nashta", "sasta", "mehnga", "bhi", "aur", "acha", "theek", "han",
    "haan", "ji", "wala", "wali", "mein", "chale", "chalega", "btao", "batao", "batayein", "zyada",
}

_ENGLISH_STRONG_WORDS = {
    "what", "which", "where", "when", "why", "how", "available", "closest", "nearest", "looking",
    "please", "would", "could", "should", "different", "rates", "prices", "everyone", "selling",
    "thanks", "thank", "can", "you", "does", "have", "list", "menu", "hello", "help", "order",
    "deliver", "delivery", "shops", "stores", "feedback", "complaint", "rating", "review",
    "send", "want", "give", "need", "with", "from", "confirm", "status", "check", "just",
}


def _detect_reply_language(message: str, last_lang: str | None = None) -> str:
    tokens = set(re.findall(r"[a-z]+", (message or "").lower()))
    if not tokens:
        return last_lang or "English"
    # Direct greetings default politely to English unless paired with Roman Urdu words
    urdu_hits = len(tokens & _ROMAN_URDU_WORDS)
    eng_hits = len(tokens & _ENGLISH_STRONG_WORDS)
    if urdu_hits >= 1 and eng_hits <= 1:
        return "Roman Urdu"
    if urdu_hits >= 2:
        return "Roman Urdu"
    if eng_hits >= 1 and urdu_hits == 0:
        return "English"
    if tokens & {"hi", "hey", "h", "yo", "sup"} and urdu_hits == 0:
        return "English"
    return last_lang or "English"


def _is_followup_question(message: str) -> bool:
    low = (message or "").strip().lower()
    if "?" in low:
        return True
    return bool(
        re.search(
            r"\b(available|availability|closest|nearest|near\s+me|price|rate|rates|cost|how\s+much|why|what\s+about|what\s+else|anything\s+else|menu|list|kya|kitne|kitna|hai|milt[ae]|mileg|consa|konsa)\b",
            low,
        )
    )


def _format_whatsapp_reply(text: str) -> str:
    cleaned = re.sub(r"<thinking>.*?</thinking>", "", text, flags=re.DOTALL | re.IGNORECASE)
    cleaned = _INTERNAL_TAG_RE.sub("", cleaned)
    cleaned = re.sub(r"`?(?:get_destinations|search_catalog|get_store_menu|list_stores|place_orders|get_delivery_rules|get_my_order_history|submit_feedback)\(\)`?", "our live list", cleaned)
    cleaned = re.sub(r"\*\*(.+?)\*\*", r"*\1*", cleaned)
    cleaned = re.sub(r"(?m)^\s*-\s+", "• ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def _tokenize(text: str) -> set[str]:
    raw = set(re.findall(r"[a-z0-9]+", text.lower()))
    expanded = set(raw)
    # Normalize plurals and common splits like "10000 mah" <-> "10000mah", "banks" -> "bank"
    for tok in raw:
        if len(tok) > 3 and tok.endswith("s"):
            expanded.add(tok[:-1])
    joined = re.sub(r"\s+", "", text.lower())
    if "10000mah" in joined:
        expanded.add("10000mah")
    if "powerbank" in joined:
        expanded.add("powerbank")
    return expanded


_HALLUCINATED_CONFIRM_RE = re.compile(
    r"(?:order\s+(?:has\s+been|is)\s+(?:successfully\s+)?(?:placed|confirmed|processed)"
    r"|i\s+have\s+placed\s+your\s+order"
    r"|successfully\s+placed\s+your\s+order"
    r"|details\s+of\s+your\s+confirmed\s+order"
    r"|will\s+be\s+delivered\s+to\s+.+shortly"
    r"|your\s+order\s+is\s+(?:confirmed|being\s+processed))",
    re.IGNORECASE,
)

_HALLUCINATED_FEEDBACK_RE = re.compile(
    r"(?:(?:feedback|complaint|review|rating|comment)\b.{0,45}\b(?:has\s+been|have\s+been|was|is)\s+(?:successfully\s+)?(?:submitted|logged|recorded|saved)"
    r"|(?:submitted|logged|recorded|saved)\s+(?:your\s+)?(?:feedback|complaint|review|rating)"
    r"|yes,?\s+your\s+(?:feedback|rating|complaint|review)\b)",
    re.IGNORECASE,
)

_CATALOG_INTENT_RE = re.compile(
    r"\b(store|stores|shop|shops|tuc|menu|menus|vendor|vendors|available|item|items|sell|price|prices|rate|rates|red\s*bull|redbull|sprite|coke|cola|pepsi|burger|zinger|coffee|tea|chai|pizza|biryani|paratha|noodles|power\s*bank)\b",
    re.IGNORECASE,
)

_UNCARRIED_BRANDS = ("red bull", "redbull", "sprite mint", "mint margarita", "monster", "gatorade")


def _looks_like_feedback(message: str) -> bool:
    low = (message or "").lower()
    has_opinion_words = bool(
        re.search(
            r"\b(bad|terrible|worst|horrible|awful|poor|slow|late|good|great|awesome|cold|stale|rude|nice|fast|love|amazing|excellent|delicious|[1-5]\s*(?:/\s*5|stars?|star))\b",
            low,
        )
    )
    if re.search(r"\b(feedback|feeback|complaint|review|complain|rate|rating)\b", low):
        if (
            not has_opinion_words
            and not re.search(r"\b[1-5]\b", low)
            and re.search(r"(?:want|wanna|would\s+like)\s+to\s+(?:give|submit|leave|make)\s+(?:a\s+)?(?:feedback|feeback|review|complaint)", low)
        ):
            return False
        if has_opinion_words or len(low.split()) >= 6:
            return True
        # e.g. "rate it 5", "rate asrarbucks"
        return bool(re.search(r"\b[1-5]\b", low))
    if re.search(r"\b(?:bad|terrible|worst|horrible|awful|stale|rude|great|awesome)\s+(?:coffee|cofeee|food|service|burger|roll|delivery|experience|tea|chai|pizza)\b", low):
        return True
    if re.search(r"\b[1-5]\s*(?:/\s*5|stars?|star)\b", low):
        return True
    return False


def _match_vendor_in_text(text: str, vendors: list[Vendor]) -> Vendor | None:
    low = re.sub(r"[^a-z0-9\s]", " ", text.lower()).strip()
    if not low:
        return None
    for v in vendors:
        short = re.sub(r"\([^)]*\)", "", v.name).lower().strip()
        if short and re.search(rf"\b{re.escape(short)}\b", low):
            return v
    # Fuzzy match for short store-only replies (e.g. "Hot an soicy", "from hot and soicy")
    cleaned = re.sub(r"^(?:from|at|store|shop)\s+", "", low).strip()
    if len(cleaned.split()) <= 4:
        norm = re.sub(r"[^a-z0-9]", "", cleaned)
        best_v, best_score = None, 0.0
        for v in vendors:
            vnorm = re.sub(r"[^a-z0-9]", "", re.sub(r"\([^)]*\)", "", v.name).lower())
            score = SequenceMatcher(None, norm, vnorm).ratio()
            if score > best_score:
                best_score = score
                best_v = v
        if best_score >= 0.68:
            return best_v
    return None


def _extract_qty_hint(text: str) -> int | None:
    stripped = re.sub(r"(?:hostel|h)\s*-?\s*\d+|\b\d+\s*mah\b|a4|fx-?\d+|\b\d+\s*(?:am|pm)\b", " ", text.lower())
    m = re.search(
        r"\b(?:make\s+it|send|order|want|buy|need|give)?\s*(\d{1,2})\s*(?:x\b|pcs?|pieces?|zingers?|burgers?|cokes?|drinks?|bottles?|rolls?|cups?|plates?|handis?|boxes?|packs?|registers?|power\s*banks?|smoothies?|chaats?|iced\s+lattes?|lattes?|coffees?|shakes?|parathas?|pizzas?|sandwiches?|omelettes?|wings?|pastas?|wraps?|shawarmas?|teas?|biryanis?|fries?)",
        stripped,
    )
    if m:
        return max(1, int(m.group(1)))
    m2 = re.fullmatch(r"\s*(?:make\s+it\s+)?(\d{1,2})\s*", stripped)
    if m2:
        val = int(m2.group(1))
        if 1 <= val <= 30:
            return val
    return None


def _collect_verified_prices(tool_name: str, result_data: dict[str, Any], out: set[int]) -> None:
    for entry in (result_data.get("matches") or []) + (result_data.get("items") or []):
        p = entry.get("price_pkr")
        if isinstance(p, int) and p > 0:
            for qty in range(1, 16):
                out.add(p * qty)
        for num in re.findall(r"\b\d{2,4}\b", str(entry.get("name") or "")):
            val = int(num)
            if val >= 40:
                out.add(val)
    for dest in result_data.get("destinations") or []:
        f = dest.get("solo_delivery_pkr")
        if isinstance(f, int) and f > 0:
            out.add(f)
    for o in result_data.get("created_orders") or []:
        sub = int(o.get("items_subtotal_excl_delivery_pkr") or 0)
        dlv = int(o.get("est_delivery_pkr") or 0)
        if sub > 0:
            out.add(sub)
        if dlv > 0:
            out.add(dlv)
        if sub + dlv > 0:
            out.add(sub + dlv)
    for o in result_data.get("orders") or []:
        sub = int(o.get("items_subtotal_excl_delivery_pkr") or 0)
        dlv = int(o.get("delivery_pkr") or 0)
        for val in (sub, dlv, sub + dlv):
            if val > 0:
                out.add(val)
    for rule in result_data.get("rules") or []:
        for num in re.findall(r"\b\d{2,5}\b", rule.get("content", "")):
            out.add(int(num))
    if tool_name == "get_destinations":
        # Common solo range floor/cap
        for d in (50, 55, 60, 65, 70, 75, 80, 250, 260, 280):
            out.add(d)


def _find_unverified_prices(reply: str, verified_prices: set[int]) -> list[int]:
    if not verified_prices:
        return []
    found: list[int] = []
    for m in re.finditer(r"(?:PKR|Rs\.?)\s*\*?\s*([0-9][0-9,]{1,6})|([0-9][0-9,]{1,6})\s*(?:PKR|Rs\.?)", reply, re.IGNORECASE):
        raw_num = (m.group(1) or m.group(2) or "").replace(",", "")
        if raw_num.isdigit():
            val = int(raw_num)
            if val >= 20 and val not in verified_prices:
                found.append(val)
    return found


class ConversationAgent:
    SESSION_TTL_SECONDS = 1200  # 20 minutes inactivity resets prior ordering context

    def __init__(self) -> None:
        self._bedrock = None
        self._history_lock = threading.Lock()
        self._history: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._history_last_at: dict[str, datetime] = {}
        self._drafts: dict[str, dict[str, Any]] = {}
        self._lang_by_customer: dict[str, str] = {}

    def clear_history(self) -> None:
        with self._history_lock:
            self._history.clear()
            self._history_last_at.clear()
            self._drafts.clear()
            self._lang_by_customer.clear()

    def get_draft_state(self, customer_key: str) -> dict[str, Any]:
        with self._history_lock:
            return dict(self._drafts.get(customer_key, {}))

    def _get_history(self, customer_key: str) -> list[dict[str, Any]]:
        now = datetime.now(timezone.utc)
        with self._history_lock:
            last_at = self._history_last_at.get(customer_key)
            if last_at and (now - last_at).total_seconds() > self.SESSION_TTL_SECONDS:
                self._history.pop(customer_key, None)
                self._history_last_at.pop(customer_key, None)
                self._drafts.pop(customer_key, None)
                return []
            return list(self._history.get(customer_key, []))

    def _update_draft(
        self,
        customer_key: str,
        *,
        vendor: Vendor | None = None,
        drop_zone_id: str | None = None,
        qty_hint: int | None = None,
        item_refs: list[str] | None = None,
        clear: bool = False,
    ) -> dict[str, Any]:
        with self._history_lock:
            if clear:
                self._drafts.pop(customer_key, None)
                return {}
            d = self._drafts.setdefault(
                customer_key,
                {"stage": "COLLECTING", "vendor_id": None, "vendor_name": None, "qty": None, "drop_zone_id": None, "item_refs": []},
            )
            if vendor:
                d["vendor_id"] = vendor.vendor_id
                d["vendor_name"] = vendor.name
            if drop_zone_id:
                d["drop_zone_id"] = drop_zone_id
            if qty_hint:
                d["qty"] = qty_hint
            if item_refs:
                existing = d.get("item_refs") or []
                for ref in item_refs:
                    if ref not in existing:
                        existing.append(ref)
                d["item_refs"] = existing[-8:]
            # Deterministic Hybrid FSM stage calculation
            if d["vendor_id"] and d["item_refs"] and d["drop_zone_id"]:
                d["stage"] = "READY"
            elif d["item_refs"] and d["drop_zone_id"] and not d["vendor_id"]:
                d["stage"] = "AWAITING_STORE"
            elif d["vendor_id"] and d["item_refs"] and not d["drop_zone_id"]:
                d["stage"] = "AWAITING_DEST"
            else:
                d["stage"] = "COLLECTING"
            return dict(d)

    def _append_history(
        self,
        customer_key: str,
        user_text: str,
        assistant_text: str,
        created_orders: list[OrderPublic] | None = None,
    ) -> None:
        now = datetime.now(timezone.utc)
        with self._history_lock:
            self._history_last_at[customer_key] = now
            if created_orders:
                self._drafts.pop(customer_key, None)
                # Explicit order boundary: isolate prior completed ordering turns so new messages start a fresh order
                summary = ", ".join(
                    f"{o.order_id} ({', '.join(f'{l.quantity}x {l.item_name}' for l in o.items)} at {o.vendor_name} -> {o.drop_zone_name}, Status: PENDING_OPERATOR_APPROVAL)"
                    for o in created_orders
                )
                self._history[customer_key] = [
                    {"role": "user", "content": [{"text": user_text}]},
                    {
                        "role": "assistant",
                        "content": [
                            {
                                "text": (
                                    f"[ORDER_SUBMITTED_BOUNDARY: Created {summary}. "
                                    "Previous cart is complete. Treat any new item requests from this customer as a BRAND NEW order, "
                                    "and call get_my_order_history() if they ask whether their order was confirmed.]"
                                )
                            }
                        ],
                    },
                ]
                return

            hist = self._history[customer_key]
            hist.append({"role": "user", "content": [{"text": user_text}]})
            hist.append({"role": "assistant", "content": [{"text": assistant_text}]})
            if len(hist) > 12:
                self._history[customer_key] = hist[-12:]

    def _bedrock_client(self):
        if self._bedrock is None:
            self._bedrock = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        return self._bedrock

    def _tool_specs(self) -> list[dict[str, Any]]:
        return [
            {
                "toolSpec": {
                    "name": "list_stores",
                    "description": "List all active GIKI Tuc stores, campus residential food stops, and outside-GIKI placeholders. Optionally filter by service_type.",
                    "inputSchema": {
                        "json": {
                            "type": "object",
                            "properties": {
                                "service_type": {
                                    "type": "string",
                                    "description": "Optional filter: 'Food & Drinks', 'Stationery & Print', 'General Store & Snacks', or 'Outside-GIKI Shops'",
                                }
                            },
                        }
                    },
                }
            },
            {
                "toolSpec": {
                    "name": "get_store_menu",
                    "description": "Get the COMPLETE real menu and prices for one specific store. Call this whenever a customer asks for the menu or items of a specific store (e.g. 'Menu for Raju', 'What does Ayan have?').",
                    "inputSchema": {
                        "json": {
                            "type": "object",
                            "properties": {
                                "vendor_id": {
                                    "type": "string",
                                    "description": "Vendor ID (e.g. 'v_raju') or store name (e.g. 'Raju', 'Ayan', 'Hot and Spicy')",
                                }
                            },
                            "required": ["vendor_id"],
                        }
                    },
                }
            },
            {
                "toolSpec": {
                    "name": "search_catalog",
                    "description": "Search items in the live store inventory by item keywords and/or vendor_id. Always call this or get_store_menu before quoting items or prices.",
                    "inputSchema": {
                        "json": {
                            "type": "object",
                            "properties": {
                                "query": {"type": "string", "description": "Item keywords like 'zinger', 'power bank', 'chai', 'register', 'paratha', 'desi'. Leave empty with vendor_id to view store menu."},
                                "vendor_id": {"type": "string", "description": "Optional vendor_id or store name filter"},
                            },
                        }
                    },
                }
            },
            {
                "toolSpec": {
                    "name": "get_destinations",
                    "description": "List valid GIKI delivery destinations and solo delivery fees.",
                    "inputSchema": {"json": {"type": "object", "properties": {}}},
                }
            },
            {
                "toolSpec": {
                    "name": "get_delivery_rules",
                    "description": "Look up public delivery slots, batching savings, or drop-off rules.",
                    "inputSchema": {
                        "json": {
                            "type": "object",
                            "properties": {"query": {"type": "string"}},
                            "required": ["query"],
                        }
                    },
                }
            },
            {
                "toolSpec": {
                    "name": "get_my_order_history",
                    "description": "Get this customer's actual recent orders and current real DynamoDB statuses (PENDING_APPROVAL, APPROVED, DISPATCHED, DELIVERED, REJECTED, EXPIRED).",
                    "inputSchema": {"json": {"type": "object", "properties": {}}},
                }
            },
            {
                "toolSpec": {
                    "name": "get_my_feedback",
                    "description": "Check what feedback/ratings have actually been saved for this customer in DynamoDB (call before answering 'did you submit my feedback?').",
                    "inputSchema": {"json": {"type": "object", "properties": {}}},
                }
            },
            {
                "toolSpec": {
                    "name": "place_orders",
                    "description": (
                        "IMMEDIATELY place one or more store orders (supports ordering from MULTIPLE vendors at once!) once store(s), item(s), "
                        "and a valid GIKI destination are known. Atomically locks a 10-min stock hold and queues for Operator approval & time-slot assignment."
                    ),
                    "inputSchema": {
                        "json": {
                            "type": "object",
                            "properties": {
                                "vendor_orders": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "vendor_id": {"type": "string"},
                                            "items": {
                                                "type": "array",
                                                "items": {
                                                    "type": "object",
                                                    "properties": {
                                                        "item_id": {"type": "string"},
                                                        "quantity": {"type": "integer"},
                                                    },
                                                    "required": ["item_id", "quantity"],
                                                },
                                            },
                                        },
                                        "required": ["vendor_id", "items"],
                                    },
                                },
                                "drop_zone_id": {"type": "string", "description": "Must be a valid destination zone_id from get_destinations()"},
                                "room_or_landmark": {"type": "string", "description": "Specific hostel/room/block noted by customer"},
                                "requested_slot": {"type": "string", "description": "Optional ONLY if the customer explicitly stated a time; otherwise leave omitted so Operator assigns it."},
                            },
                            "required": ["vendor_orders", "drop_zone_id"],
                        }
                    },
                }
            },
            {
                "toolSpec": {
                    "name": "submit_feedback",
                    "description": "Save customer feedback, review, complaint, or star rating to the Feedback database whenever a user shares feedback or a complaint.",
                    "inputSchema": {
                        "json": {
                            "type": "object",
                            "properties": {
                                "message": {"type": "string", "description": "Customer's feedback text"},
                                "vendor_name": {"type": "string", "description": "Optional store name if feedback is about a specific vendor, else 'General'"},
                                "rating": {"type": "integer", "description": "Optional 1 to 5 star rating"},
                                "category": {"type": "string", "description": "One of: Service, Food Quality, Delivery, App/Bot, Other"},
                            },
                            "required": ["message"],
                        }
                    },
                }
            },
        ]

    def _exec_tool(
        self,
        name: str,
        tool_input: dict[str, Any],
        *,
        customer_key: str,
        customer_alias: str,
        masked_phone: str,
        raw_sender_id: str,
        raw_phone_digits: str | None,
        raw_message: str,
        channel: str,
        zones: list[Zone],
        vendors: list[Vendor],
        items: list[InventoryItem],
        policies: list[PolicyChunk],
        provider_label: str,
        created_orders_out: list[OrderPublic],
        session_dest_ids: set[str] | None = None,
        session_vendor_ids: set[str] | None = None,
        session_any_vendor: bool = False,
        session_text: str = "",
    ) -> dict[str, Any]:
        dest_zones = [z for z in zones if z.zone_type == "DESTINATION"] or zones
        dest_by_id = {z.zone_id: z for z in dest_zones}
        vendors_by_id = {v.vendor_id: v for v in vendors}
        items_by_id = {i.item_id: i for i in items}

        def _find_vendor(raw_vid: str | None) -> Vendor | None:
            if not raw_vid:
                return None
            if raw_vid in vendors_by_id:
                return vendors_by_id[raw_vid]
            norm_v = re.sub(r"[^a-z0-9]", "", raw_vid.lower())
            if not norm_v:
                return None
            exact = next(
                (v for v in vendors if norm_v in re.sub(r"[^a-z0-9]", "", v.name.lower()) or re.sub(r"[^a-z0-9]", "", v.name.lower()) in norm_v),
                None,
            )
            if exact:
                return exact
            # Fuzzy fallback handles minor customer typos like "hot an soicy" -> "Hot and Spicy (Tuc)"
            best_v, best_score = None, 0.0
            for v in vendors:
                v_clean = re.sub(r"\([^)]*\)", "", v.name).lower()
                v_norm = re.sub(r"[^a-z0-9]", "", v_clean)
                score = SequenceMatcher(None, norm_v, v_norm).ratio()
                if score > best_score:
                    best_score = score
                    best_v = v
            return best_v if best_score >= 0.68 else None

        def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
            r = 6371.0
            dlat = math.radians(lat2 - lat1)
            dlng = math.radians(lng2 - lng1)
            a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlng / 2) ** 2
            return round(2 * r * math.asin(min(1.0, math.sqrt(a))), 2)

        active_dest_id = None
        if session_dest_ids and len(session_dest_ids) == 1:
            active_dest_id = next(iter(session_dest_ids))
        active_dest_zone = dest_by_id.get(active_dest_id) if active_dest_id else None
        zones_by_id = {z.zone_id: z for z in zones}

        def _vendor_distance_km(vid: str) -> float | None:
            v = vendors_by_id.get(vid)
            hub = zones_by_id.get(v.zone_id) if v else None
            if hub and active_dest_zone:
                return _haversine_km(active_dest_zone.lat, active_dest_zone.lng, hub.lat, hub.lng)
            return None

        now_pkt = datetime.now(timezone.utc) + timedelta(hours=5)
        cur_pkt_hr = now_pkt.hour
        cur_pkt_str = now_pkt.strftime("%I:%M %p PKT").lstrip("0")

        def _is_vendor_open(v: Vendor | None) -> bool:
            if not v:
                return True
            if v.open_hour_pkt == 0 and v.close_hour_pkt >= 24:
                return True
            return v.open_hour_pkt <= cur_pkt_hr < v.close_hour_pkt

        def _vendor_hours_label(v: Vendor | None) -> str:
            if not v or (v.open_hour_pkt == 0 and v.close_hour_pkt >= 24):
                return "24 Hours / Campus Schedule"
            oh = f"{v.open_hour_pkt % 12 or 12}:00 {'AM' if v.open_hour_pkt < 12 else 'PM'}"
            ch = f"{v.close_hour_pkt % 12 or 12}:00 {'AM' if v.close_hour_pkt < 12 else 'PM'}"
            return f"{oh} – {ch} PKT"

        def _item_payload(i: InventoryItem) -> dict[str, Any]:
            v = vendors_by_id.get(i.vendor_id)
            open_now = _is_vendor_open(v)
            d: dict[str, Any] = {
                "item_id": i.item_id,
                "name": i.name,
                "vendor_id": i.vendor_id,
                "vendor_name": i.vendor_name,
                "price_pkr": i.price_pkr,
                "weight_kg": i.weight_kg,
                "availability": "In Stock" if i.stock_available > 0 else "Out of Stock",
                "store_open_now": open_now,
                "store_hours": _vendor_hours_label(v),
            }
            dkm = _vendor_distance_km(i.vendor_id)
            if dkm is not None:
                d["distance_from_customer_km"] = dkm
            return d

        if name == "list_stores":
            stype = (tool_input.get("service_type") or "").strip().lower()
            filtered = [v for v in vendors if not stype or stype in v.service_type.lower() or stype in v.category.lower()]
            rows = []
            for v in filtered:
                hub = zones_by_id.get(v.zone_id)
                dkm = _haversine_km(active_dest_zone.lat, active_dest_zone.lng, hub.lat, hub.lng) if (hub and active_dest_zone) else None
                rows.append(
                    {
                        "vendor_id": v.vendor_id,
                        "name": v.name,
                        "service_type": v.service_type,
                        "category": v.category,
                        "location_type": v.location_type,
                        "hub_area": hub.name if hub else v.zone_id,
                        "distance_from_customer_km": dkm,
                        "open_now": _is_vendor_open(v),
                        "hours": _vendor_hours_label(v),
                    }
                )
            rows.sort(
                key=lambda r: (
                    0 if r["open_now"] else 1,
                    r["distance_from_customer_km"] if r["distance_from_customer_km"] is not None else 999.0,
                )
            )
            return {
                "current_pkt_time": cur_pkt_str,
                "stores": rows,
                "customer_destination": active_dest_zone.name if active_dest_zone else None,
                "note": "List ONLY exact store names from `stores`. Stores with open_now=False are currently closed (e.g. Breakfast Only at night).",
            }

        if name == "get_store_menu":
            v = _find_vendor(tool_input.get("vendor_id"))
            if not v:
                return {
                    "ok": False,
                    "error": "Store not found.",
                    "valid_stores": [{"vendor_id": x.vendor_id, "name": x.name} for x in vendors],
                }
            store_items = [i for i in items if i.vendor_id == v.vendor_id]
            return {
                "ok": True,
                "current_pkt_time": cur_pkt_str,
                "store": {
                    "vendor_id": v.vendor_id,
                    "name": v.name,
                    "service_type": v.service_type,
                    "location_type": v.location_type,
                    "open_now": _is_vendor_open(v),
                    "hours": _vendor_hours_label(v),
                },
                "items": [_item_payload(i) for i in store_items],
            }

        if name == "search_catalog":
            query = (tool_input.get("query") or "").strip()
            raw_vid = (tool_input.get("vendor_id") or "").strip()
            v_match = _find_vendor(raw_vid)
            resolved_vid = v_match.vendor_id if v_match else ""
            q_low = query.lower()
            if resolved_vid and (not query or q_low in {"menu", "all", "items", "list"}):
                store_items = [i for i in items if i.vendor_id == resolved_vid]
                return {"retrieval_mode": "store-menu", "current_pkt_time": cur_pkt_str, "matches": [_item_payload(i) for i in store_items]}
            hybrid_hits = rag_engine.retrieve_items_hybrid(
                query,
                items,
                vendor_id=resolved_vid or None,
                top_k=18,
            )
            results = [itm for itm, _ in hybrid_hits]
            # Sort currently open shops before closed-hours shops (e.g. Breakfast-only Kitchen Cuisine at night)
            results.sort(key=lambda itm: 0 if _is_vendor_open(vendors_by_id.get(itm.vendor_id)) else 1)

            q_tokens = _tokenize(query) - {"is", "are", "the", "a", "an", "any", "have", "do", "you", "for", "with", "want", "order", "get", "me", "available", "pls", "plz", "please"}
            exact_hit = False
            if q_tokens and results:
                for itm in results[:8]:
                    item_blob = f"{itm.name} {' '.join(itm.aliases)}".lower()
                    item_tokens = _tokenize(item_blob)
                    if q_tokens <= item_tokens or q_low in item_blob:
                        exact_hit = True
                        break

            payload: dict[str, Any] = {
                "retrieval_mode": "hybrid-rrf",
                "current_pkt_time": cur_pkt_str,
                "exact_match_found": exact_hit,
                "matches": [_item_payload(i) for i in results],
            }
            if results and not exact_hit and q_tokens:
                payload["note"] = (
                    f"CRITICAL: Exact item '{query}' is NOT carried in our catalog! "
                    "You MUST explicitly tell the customer we do NOT carry that exact item FIRST, "
                    "before mentioning any alternatives (`matches`). NEVER pretend we have it, and NEVER place an order for an alternative without explicit confirmation!"
                )
            elif any(not _is_vendor_open(vendors_by_id.get(i.vendor_id)) for i in results):
                payload["hours_note"] = (
                    f"Current time is {cur_pkt_str}. Any store with store_open_now=False (e.g. Breakfast Only 7 AM–12 PM) is CLOSED right now — "
                    "recommend OPEN stores first unless the customer wants a morning pre-order!"
                )
            if not results:
                zone_hit = detect_explicit_zone_id(query, set(dest_by_id.keys()))
                if zone_hit:
                    payload["detected_destination"] = {
                        "drop_zone_id": zone_hit,
                        "name": dest_by_id[zone_hit].name,
                        "hint": "The query you searched is actually a GIKI delivery destination, NOT a product!",
                    }
                    if resolved_vid:
                        payload["matches"] = [_item_payload(i) for i in items if i.vendor_id == resolved_vid]
                else:
                    payload["note"] = (
                        "Zero matching catalog items found. Do NOT invent any item names! "
                        "Instead call list_stores() or get_store_menu(vendor_id) and tell the customer which real stores exist or ask which store's menu they want."
                    )
            return payload

        if name == "get_destinations":
            return {
                "destinations": [
                    {"zone_id": z.zone_id, "name": z.name, "solo_delivery_pkr": z.solo_delivery_pkr, "notes": z.notes}
                    for z in dest_zones
                ]
            }

        if name == "get_delivery_rules":
            q = tool_input.get("query") or "delivery slots"
            hits = rag_engine.retrieve(q, policies, top_k=3, include_internal=False)
            if not hits:
                return {"rules": [], "note": "No matching public policy found. Do NOT fabricate rules."}
            return {"rules": [{"title": p.title, "content": p.content, "score": score} for p, score in hits]}

        if name == "get_my_order_history":
            mine = [o for o in store.list_orders() if o.customer_key == customer_key and o.items]
            return {
                "orders": [
                    {
                        "order_id": o.order_id,
                        "status": o.status.value,
                        "store": o.vendor_name,
                        "items": [f"{l.quantity}x {l.item_name}" for l in o.items],
                        "items_subtotal_excl_delivery_pkr": o.subtotal_pkr,
                        "delivery_pkr": o.est_solo_delivery_pkr,
                        "destination": o.drop_zone_name,
                        "slot": o.requested_slot,
                    }
                    for o in mine[:8]
                ]
            }

        if name == "get_my_feedback":
            mine_fb = [f for f in store.list_feedback() if f.customer_key == customer_key]
            return {
                "saved_feedback_count": len(mine_fb),
                "feedback": [
                    {
                        "feedback_id": f.feedback_id,
                        "vendor_name": f.vendor_name,
                        "rating": f.rating,
                        "message": f.message,
                        "created_at": f.created_at,
                    }
                    for f in mine_fb[:6]
                ],
            }

        if name == "place_orders":
            low_raw = (raw_message or "").lower()
            for brand in _UNCARRIED_BRANDS:
                if brand in low_raw and not re.search(r"\b(coke|cola|pepsi|sprite\s+bottle|instead|alternative|other|cold\s*drink)\b", low_raw):
                    return {
                        "ok": False,
                        "error": f"We do NOT carry '{brand}'. Do NOT place an unconfirmed substitute item — tell the customer '{brand}' is unavailable and ask if they want a listed alternative.",
                    }
            if session_dest_ids is not None and not session_dest_ids:
                return {
                    "ok": False,
                    "error": (
                        "Customer has NOT provided any GIKI delivery destination yet in this order! "
                        "Do NOT guess a default destination. Ask the customer for their GIKI delivery destination "
                        "(do NOT mention any internal tool names like get_destinations)."
                    ),
                    "valid_destinations": [{"drop_zone_id": z.zone_id, "name": z.name, "covers": z.notes} for z in dest_zones],
                }
            orig_raw_dest = (tool_input.get("drop_zone_id") or "").strip()
            room_hint = (tool_input.get("room_or_landmark") or "").strip()
            valid_dest_ids = set(dest_by_id.keys())
            raw_dest = orig_raw_dest
            if raw_dest not in dest_by_id:
                matched_dest = detect_explicit_zone_id(raw_dest, valid_dest_ids) or next(
                    (z.zone_id for z in dest_zones if z.name.lower() == raw_dest.lower() or raw_dest.lower() in z.name.lower()),
                    None,
                )
                raw_dest = (
                    matched_dest
                    or detect_explicit_zone_id(room_hint, valid_dest_ids)
                    or detect_explicit_zone_id(raw_message, valid_dest_ids)
                    or (next(iter(session_dest_ids)) if session_dest_ids and len(session_dest_ids) == 1 else "")
                )
            if raw_dest not in dest_by_id:
                return {
                    "ok": False,
                    "error": (
                        "Invalid or missing drop_zone_id. Valid GIKI hostels are ONLY Hostel 1 to Hostel 13 "
                        "(H1–H10 = Senior Hostels, H11–H12 = Freshers Hostels, H13 = Girls Hostels). "
                        "NEVER invent Hostel 14–50 and NEVER mention internal tool names! Pick ONLY from valid_destinations below or ask the customer."
                    ),
                    "valid_destinations": [{"drop_zone_id": z.zone_id, "name": z.name, "covers": z.notes} for z in dest_zones],
                }
            drop_zone = dest_by_id[raw_dest]
            raw_slot = normalize_slot(tool_input.get("requested_slot"), raw_message)
            room = (room_hint or (orig_raw_dest if orig_raw_dest not in valid_dest_ids and orig_raw_dest else "") or drop_zone.name).strip()

            vendor_orders = tool_input.get("vendor_orders") or []
            if not vendor_orders:
                return {"ok": False, "error": "vendor_orders cannot be empty."}

            def _resolve_item(raw_iid: str | None, vendor_hint: Vendor | None) -> InventoryItem | None:
                if not raw_iid:
                    return None
                if raw_iid in items_by_id:
                    return items_by_id[raw_iid]
                norm = re.sub(r"[^a-z0-9]", "", raw_iid.lower())
                pool = [i for i in items if not vendor_hint or i.vendor_id == vendor_hint.vendor_id]
                for i in pool:
                    if norm and norm in re.sub(r"[^a-z0-9]", "", i.name.lower()):
                        return i
                for i in items:
                    if norm and norm in re.sub(r"[^a-z0-9]", "", i.name.lower()):
                        return i
                return None

            now = datetime.now(timezone.utc)
            now_iso = now.isoformat()
            hold_exp = (now + timedelta(seconds=settings.hold_ttl_seconds)).isoformat()

            placed_summaries: list[dict[str, Any]] = []
            grouped_lines: dict[str, list[OrderLineItem]] = defaultdict(list)
            for vo in vendor_orders:
                vendor_hint = _find_vendor(vo.get("vendor_id"))
                for entry in vo.get("items") or []:
                    inv = _resolve_item(entry.get("item_id"), vendor_hint)
                    if not inv:
                        return {
                            "ok": False,
                            "error": f"Unknown item '{entry.get('item_id')}'. Call search_catalog() or get_store_menu() first to get exact item_id and vendor_id.",
                        }
                    qty = max(1, int(entry.get("quantity", 1) or 1))
                    # Prevent LLM confusing bare hostel number ("12" -> Hostel 12) with item quantity
                    if (
                        re.fullmatch(r"\s*\d{1,2}\s*", raw_message or "")
                        and detect_explicit_zone_id(raw_message, valid_dest_ids)
                        and qty == int(raw_message.strip())
                    ):
                        saved_draft = self.get_draft_state(customer_key)
                        qty = max(1, int(saved_draft.get("qty") or 1))
                    grouped_lines[inv.vendor_id].append(
                        OrderLineItem(
                            item_id=inv.item_id,
                            item_name=inv.name,
                            vendor_id=inv.vendor_id,
                            quantity=qty,
                            unit_price_pkr=inv.price_pkr,
                            weight_kg=round(inv.weight_kg * qty, 2),
                            line_total_pkr=inv.price_pkr * qty,
                        )
                    )

            for vid, lines in grouped_lines.items():
                vendor = vendors_by_id[vid]
                if not lines:
                    continue

                if session_vendor_ids is not None and vid not in session_vendor_ids and not session_any_vendor:
                    stop_w = {
                        "want", "order", "need", "give", "send", "make", "plz", "please", "with", "from", "this",
                        "that", "one", "two", "three", "four", "five", "hostel", "room", "deliver", "delivery",
                        "okay", "ok", "for", "and", "the", "a", "an", "to", "at", "in", "of", "se", "ko", "mein",
                        "bhai", "kar", "dein", "do", "chahiye", "hai", "hain", "hi", "hello",
                    }
                    sess_stems = {
                        w.rstrip("s")
                        for w in _tokenize(re.sub(r"\bh\s*-?\s*\d+\b", " ", session_text or raw_message or ""))
                        if len(w) >= 3 and not w.isdigit() and w not in stop_w
                    }
                    open_competing: set[str] = set()
                    for li in lines:
                        inv_li = items_by_id.get(li.item_id)
                        if not inv_li:
                            continue
                        inv_stems = {w.rstrip("s") for w in _tokenize(f"{inv_li.name} {' '.join(inv_li.aliases)}") if len(w) >= 3}
                        matched_stems = sess_stems & inv_stems
                        if not matched_stems:
                            matched_stems = {
                                w.rstrip("s")
                                for w in _tokenize(re.sub(r"\([^)]*\)", "", inv_li.name))
                                if len(w) >= 4 and w.lower() not in re.sub(r"\([^)]*\)", "", vendor.name).lower()
                            }
                        for cand in items:
                            if cand.stock_available <= 0 or not _is_vendor_open(vendors_by_id.get(cand.vendor_id)):
                                continue
                            cand_stems = {w.rstrip("s") for w in _tokenize(f"{cand.name} {' '.join(cand.aliases)}") if len(w) >= 3}
                            if matched_stems and matched_stems <= cand_stems:
                                open_competing.add(cand.vendor_id)
                    if len(open_competing) > 1:
                        opts = ", ".join(vendors_by_id[v_id].name for v_id in sorted(open_competing)[:5])
                        return {
                            "ok": False,
                            "error": (
                                f"Customer has NOT selected a store yet, and {len(open_competing)} open stores carry matching items ({opts}). "
                                "Do NOT choose a store automatically unless the customer said 'any vendor'. "
                                "List the open matching stores with their exact prices and ask WHICH store they want to order from!"
                            ),
                        }

                try:
                    store.reserve_items_atomic(lines)
                except InsufficientStockError as stock_err:
                    return {
                        "ok": False,
                        "error": f"Requested quantity of '{stock_err.item_name}' is not available right now at {vendor.name}. Do NOT tell the customer the exact stock count; politely say the requested quantity is unavailable and offer to adjust quantity or pick another store.",
                    }

                slot = raw_slot if raw_slot != "N/A" else (next_30m_slot_pkt() if vendor.location_type == "OUTSIDE_GIKI" else "Express Now (~20m)")
                oid = f"ORD-{uuid.uuid4().hex[:6].upper()}"
                subtotal = sum(l.line_total_pkr for l in lines)
                total_wt = round(sum(l.weight_kg for l in lines), 2)
                has_fragile = any(items_by_id[l.item_id].fragile for l in lines)
                vehicle = pick_vehicle(total_wt, vendor.location_type, has_fragile, [drop_zone.zone_id])
                hub_zone = zones_by_id.get(vendor.zone_id, drop_zone)
                est_deliv, _rt_km = calculate_delivery_fee_pkr(vendor.location_type, hub_zone.lat, hub_zone.lng, drop_zone)
                op_id, op_name = store.pick_next_operator()
                items_bullets = "\n".join(f"• {l.quantity}x {l.item_name} — *Rs. {l.line_total_pkr}*" for l in lines)
                receipt_draft = (
                    f"*Order Confirmed ({vendor.name}):*\n{items_bullets}\n"
                    f"• Items Subtotal (excl. delivery): *Rs. {subtotal}*\n"
                    f"• Delivery Fee: *Rs. {est_deliv}*\n"
                    f"• Total COD: *Rs. {subtotal + est_deliv}*\n"
                    f"• Destination: *{drop_zone.name}* ({room})\n"
                    f"• Delivery Slot: *{slot}*"
                )
                order = OrderPublic(
                    order_id=oid,
                    customer_key=customer_key,
                    customer_alias=customer_alias,
                    customer_phone_masked=masked_phone,
                    raw_message=raw_message,
                    channel=channel,  # type: ignore[arg-type]
                    intent="ORDER",
                    items=lines,
                    vendor_id=vendor.vendor_id,
                    vendor_name=vendor.name,
                    drop_zone_id=drop_zone.zone_id,
                    drop_zone_name=drop_zone.name,
                    room_or_landmark=room,
                    requested_slot=slot,
                    recommended_vehicle=vehicle,
                    subtotal_pkr=subtotal,
                    est_solo_delivery_pkr=est_deliv,
                    total_weight_kg=total_wt,
                    ai_reply_draft=receipt_draft,
                    ai_provider_used=provider_label,
                    rag_sources_used=[],
                    status=OrderStatus.PENDING_APPROVAL,
                    assigned_operator_id=op_id,
                    assigned_operator_name=op_name,
                    hold_expires_at=hold_exp,
                    created_at=now_iso,
                    updated_at=now_iso,
                )
                store.save_order(order, customer_raw_id=raw_sender_id, customer_phone_raw=raw_phone_digits)
                store.log_audit(
                    "AI_AGENT",
                    "TEMP_HOLD_ASSIGNED_OP",
                    order.order_id,
                    {"vendor": vendor.name, "subtotal": subtotal, "delivery_pkr": est_deliv, "assigned_op": op_name},
                )
                created_orders_out.append(order)
                placed_summaries.append(
                    {
                        "order_id": oid,
                        "store": vendor.name,
                        "status": "PENDING_OPERATOR_APPROVAL",
                        "items_subtotal_excl_delivery_pkr": subtotal,
                        "est_delivery_pkr": est_deliv,
                        "destination": drop_zone.name,
                        "default_slot": slot,
                    }
                )

            return {"ok": True, "created_orders": placed_summaries}

        if name == "submit_feedback":
            raw_v = (tool_input.get("vendor_name") or "").strip()
            resolved_v = _find_vendor(raw_v) or _match_vendor_in_text(raw_message, vendors)
            final_vname = resolved_v.name if resolved_v else (raw_v or "General")
            raw_rating = tool_input.get("rating")
            if raw_rating is None:
                m_star = re.search(r"\b([1-5])\s*(?:/\s*5|stars?|star)\b", raw_message, re.IGNORECASE)
                if m_star:
                    raw_rating = int(m_star.group(1))
            fb = FeedbackItem(
                feedback_id=f"FB-{uuid.uuid4().hex[:6].upper()}",
                customer_key=customer_key,
                customer_alias=customer_alias,
                customer_phone_masked=masked_phone,
                vendor_name=final_vname,
                rating=int(raw_rating) if raw_rating is not None else None,
                category=(tool_input.get("category") or "Service").strip() or "Service",
                message=(tool_input.get("message") or raw_message).strip(),
                created_at=datetime.now(timezone.utc).isoformat(),
                is_synthetic=(channel == "simulator"),
            )
            store.save_feedback(fb)
            return {"ok": True, "feedback_id": fb.feedback_id, "vendor_name": final_vname, "status": "SAVED"}

        return {"error": f"Unknown tool: {name}"}

    def run_turn(
        self,
        *,
        message: str,
        customer_key: str,
        customer_alias: str,
        masked_phone: str,
        raw_sender_id: str,
        raw_phone_digits: str | None,
        channel: str,
        zones: list[Zone],
        vendors: list[Vendor],
        items: list[InventoryItem],
        policies: list[PolicyChunk],
    ) -> tuple[str, str, list[OrderPublic]]:
        """
        Runs a multi-turn tool-using agent loop via Amazon Bedrock Converse.
        Returns (reply_text, provider_used, created_orders).
        """
        # Ignore punctuation-only noise like "." or "?"
        if not re.search(r"[a-zA-Z0-9\u0600-\u06FF]", message or ""):
            return "How can I help with your GIKI order? Ask for *services*, *which shops*, or tell us Store + Item + Destination.", "guard-empty", []

        with self._history_lock:
            prev_lang = self._lang_by_customer.get(customer_key)
        target_lang = _detect_reply_language(message, prev_lang)
        with self._history_lock:
            self._lang_by_customer[customer_key] = target_lang

        lang_instruction = (
            "Respond in natural, friendly Roman Urdu (mixing English product/location names cleanly)."
            if target_lang == "Roman Urdu"
            else "Respond strictly in clear, helpful English (do NOT use unrequested Urdu phrases)."
        )

        now_pkt_ctx = (datetime.now(timezone.utc) + timedelta(hours=5)).strftime("%I:%M %p PKT").lstrip("0")
        cust_orders_all = [o for o in store.list_orders() if o.customer_key == customer_key and o.items]
        latest_ord_vendor = cust_orders_all[0].vendor_name if cust_orders_all else None
        my_fb_count = sum(1 for f in store.list_feedback() if f.customer_key == customer_key)

        system_prompt = (
            "You are Karobar Desk, the central GIKI campus & outside-GIKI multi-store WhatsApp assistant.\n"
            "You MUST call tools for all store, menu, destination, and order data — NEVER guess or hallucinate!\n"
            "STRICT RULES:\n"
            f"1. LANGUAGE MATCHING: {lang_instruction} Always match the customer's LATEST language cleanly.\n"
            "2. CONVERSATION, FOLLOW-UP QUESTIONS & ORDER BOUNDARIES: Always check history & CUSTOMER_CONTEXT first so follow-ups ('H11', 'Hot an soicy', 'from hot and spicy', '12', or 'rate it as great coffee' after ordering from Asrarbucks) resolve cleanly! "
            "HOWEVER, if the customer asks a NEW question (e.g. about another item's availability, prices/rates, why rates differ, closest store, or a store menu), ALWAYS answer their LATEST question completely FIRST using tools — NEVER ignore their new question to demand a destination! Treat any `[ORDER_SUBMITTED_BOUNDARY]` as the end of a previous order.\n"
            "3. GREETINGS ('hi', 'salam', 'hello', 'h'): Briefly greet them and ask which service category they want (Food & Drinks, Stationery & Print, General Store & Snacks, Outside-GIKI Shops) and which store.\n"
            "4. STORE / TUC / SERVICE QUERIES ('which shops', 'all stores name', 'tuc menu', 'tum log kia baichtr ho', 'closest to me'): ALWAYS call list_stores() and return ONLY exact store names from tool results! NEVER invent fictional store names like Fresh Bites, Print Hub, Snack Shack, or Campus Mart!\n"
            "5. ITEM SEARCH, OPERATING HOURS & NO SILENT SUBSTITUTION: Always call get_store_menu() or search_catalog() before listing items or prices. "
            "If `exact_match_found=False` (e.g. 'red bull' or 'sprite mint' is not carried), state EXPLICITLY that we do NOT have that exact item FIRST before suggesting alternatives, and NEVER silently order a substitute (e.g. NEVER order Coke when customer wanted Red Bull!). "
            "Check `CURRENT_PKT_TIME` and `open_now` / `store_open_now` — NEVER recommend breakfast-only shops (`open_now=False`, e.g. Kitchen Cuisine 7 AM–12 PM) for current orders at night unless they explicitly ask to pre-order for morning!\n"
            "6. PLACING ORDERS IMMEDIATELY & VALID DESTINATIONS: As soon as store(s), item(s) (default qty=1), and a valid GIKI destination are clear, call place_orders(...) IMMEDIATELY. Valid GIKI hostels are ONLY Hostel 1–13 (H1–H10 = Senior Hostels, H11–H12 = Freshers Hostels, H13 = Girls Hostels) plus campus zones — NEVER invent Hostel 14–50 or dump 30-min time slots!\n"
            "7. FEEDBACK & TRUTHFULNESS: Whenever the customer gives any feedback, complaint, or rating (even across follow-up turns like 'rate it as great coffee', using `latest_order_vendor` from context if they say 'it' or default 'General'), ALWAYS call submit_feedback() BEFORE saying it was submitted! If they ask 'did you submit it?', call get_my_feedback() and check `saved_feedback_count` — NEVER lie if it wasn't saved! NEVER say an order is placed unless place_orders() succeeded or get_my_order_history() confirmed it.\n"
            "8. OFF-TOPIC CHAT ONLY ('1+1', math riddles, roleplay games unrelated to shopping): Politely reply that Karobar Desk only assists with GIKI & outside-GIKI store deliveries, menus, orders, and feedback.\n"
            "9. PRIVACY & WHATSAPP STYLE: NEVER reveal exact stock counts. NEVER output `[INTERNAL_...]` tags, tool names, DynamoDB, or words like 'item ID' or 'vendor ID'. Use WhatsApp *bold* and '• ' bullets."
        )

        history = self._get_history(customer_key)
        dest_by_id = {z.zone_id: z for z in zones if z.zone_type == "DESTINATION"}
        valid_dest_keys = set(dest_by_id.keys())

        def _scan_dests(txt: str) -> set[str]:
            found: set[str] = set()
            dh = detect_explicit_zone_id(txt, valid_dest_keys)
            if dh:
                found.add(dh)
            low_t = txt.lower()
            for zid, z in dest_by_id.items():
                if z.name.lower() in low_t:
                    found.add(zid)
            return found

        def _scan_vendors(txt: str) -> set[str]:
            found: set[str] = set()
            low_t = re.sub(r"[^a-z0-9\s]", " ", (txt or "").lower()).strip()
            for v in vendors:
                short = re.sub(r"\([^)]*\)", "", v.name).lower().strip()
                if short and re.search(rf"\b{re.escape(short)}\b", low_t):
                    found.add(v.vendor_id)
            mv = _match_vendor_in_text(txt, vendors)
            if mv:
                found.add(mv.vendor_id)
            return found

        session_dest_ids: set[str] = _scan_dests(message)
        session_vendor_ids: set[str] = _scan_vendors(message)
        active_user_texts: list[str] = []
        # Scan only active turns AFTER the last completed-order boundary
        boundary_idx = -1
        for idx, h in enumerate(history):
            if any("[ORDER_SUBMITTED_BOUNDARY:" in (b.get("text") or "") for b in h.get("content", [])):
                boundary_idx = idx
        for h in history[boundary_idx + 1 :]:
            if h.get("role") == "user":
                for b in h.get("content", []):
                    ut = b.get("text") or ""
                    active_user_texts.append(ut)
                    session_dest_ids |= _scan_dests(ut)
                    session_vendor_ids |= _scan_vendors(ut)
        active_user_texts.append(message)
        session_text_all = " ".join(active_user_texts)
        session_any_vendor = bool(
            re.search(
                r"\b(any\s*(?:vendor|store|shop|one)|i\s*don'?t\s*care|koi\s*bhi|kis+i\s*(?:bhi)?\s*(?:shop|store|se)|whichever)\b",
                session_text_all.lower(),
            )
        )

        dest_hint_id = detect_explicit_zone_id(message, valid_dest_keys)
        vendor_hint_msg = _match_vendor_in_text(message, vendors)
        # If bare integer matched a hostel number ("12" -> FRESHERS_HOSTELS), do not overwrite qty with 12
        is_bare_number = bool(re.fullmatch(r"\s*\d{1,2}\s*", message or ""))
        qty_hint_msg = None if (dest_hint_id and is_bare_number) else _extract_qty_hint(message)
        draft = self._update_draft(
            customer_key,
            vendor=vendor_hint_msg,
            drop_zone_id=dest_hint_id or (next(iter(session_dest_ids)) if len(session_dest_ids) == 1 else None),
            qty_hint=qty_hint_msg,
        )
        fsm_summary = (
            f"stage={draft.get('stage', 'COLLECTING')}, "
            f"vendor={draft.get('vendor_name') or 'UNSET'} ({draft.get('vendor_id') or 'none'}), "
            f"qty={draft.get('qty') or 'UNSET'}, "
            f"drop_zone_id={draft.get('drop_zone_id') or 'UNSET'}, "
            f"candidate_items={'; '.join((draft.get('item_refs') or [])[:4]) or 'none'}"
        )

        is_question = _is_followup_question(message)
        question_hint = (
            " IMPORTANT: The customer asked a NEW question — answer this latest question completely FIRST using tools before mentioning any earlier draft!"
            if is_question
            else ""
        )
        lang_hint = f"[LANGUAGE_RULE: Reply strictly in {target_lang}.]"
        ctx_hint = (
            f"\n[CUSTOMER_CONTEXT: current_pkt_time={now_pkt_ctx}, "
            f"latest_ordered_store={latest_ord_vendor or 'none'}, "
            f"saved_feedback_count={my_fb_count}]"
        )
        fb_hint = (
            f"\n[FEEDBACK_HINT: Customer is sharing feedback/rating! Use latest_ordered_store ({latest_ord_vendor or 'General'}) if they refer to 'it', and call submit_feedback() RIGHT NOW before replying!]"
            if _looks_like_feedback(message)
            else ""
        )
        vendors_by_id_map = {v.vendor_id: v for v in vendors}
        eff_vendor = vendor_hint_msg or (
            vendors_by_id_map.get(next(iter(session_vendor_ids)))
            if len(session_vendor_ids) == 1
            else vendors_by_id_map.get(draft.get("vendor_id") or "")
        )
        model_user_text = f"{message}\n\n{lang_hint}{ctx_hint}{fb_hint}"
        if dest_hint_id:
            bare_note = (
                f" CRITICAL: '{message.strip()}' is Hostel {message.strip()} (the delivery destination), NOT an item quantity! Keep quantity={draft.get('qty') or 1} from HYBRID_FSM_STATE!"
                if is_bare_number
                else ""
            )
            ready_hint = (
                f" BOTH store ({eff_vendor.name} / {eff_vendor.vendor_id}) AND destination ({dest_by_id[dest_hint_id].name}) are specified! "
                "If customer asked for a generic item (e.g. 'zinger' or 'burger'), select that store's standard base item (e.g. 'Zinger Burger', not Wrap/Supreme unless asked) and if all requested item(s) exist at that store, call place_orders(drop_zone_id='" + dest_hint_id + "') IMMEDIATELY without asking confirmation!"
                if (eff_vendor and not is_question)
                else ""
            )
            model_user_text = (
                f"{message}\n\n{lang_hint}{ctx_hint}{fb_hint}\n"
                f"[HYBRID_FSM_STATE: {fsm_summary}]\n"
                f"[INTERNAL ROUTING HINT: Customer message matches destination {dest_by_id[dest_hint_id].name} "
                f"(drop_zone_id='{dest_hint_id}').{bare_note}{ready_hint}{question_hint} Do NOT search the food/product catalog for this destination name! "
                "ONLY call place_orders(drop_zone_id=...) once a specific store is known (from this message or history) OR the customer says 'any vendor'. "
                "If a customer asked for an unavailable drink/add-on at that store, NEVER ask for an 'item ID' — state it's unavailable at that store and offer ordering the available item OR splitting with a drink store.]"
            )
        elif session_dest_ids or draft.get("item_refs"):
            dest_name_ctx = dest_by_id[next(iter(session_dest_ids))].name if len(session_dest_ids) == 1 else "session destination"
            ready_ctx = (
                f" BOTH store ({eff_vendor.name} / {eff_vendor.vendor_id}) AND destination ({dest_name_ctx}) are now specified! "
                "If customer asked for a generic item (e.g. 'zingers' or 'burger'), select that store's standard base item (e.g. 'Zinger Burger', not Wrap/Supreme unless asked) and if all requested item(s) exist, call place_orders() IMMEDIATELY!"
                if (eff_vendor and len(session_dest_ids) == 1 and not is_question)
                else ""
            )
            model_user_text = (
                f"{message}\n\n{lang_hint}{ctx_hint}{fb_hint}\n"
                f"[HYBRID_FSM_STATE: {fsm_summary}]\n"
                f"[INTERNAL SESSION CONTEXT: Preserve filled slots from HYBRID_FSM_STATE above!{ready_ctx}{question_hint} "
                "ONLY call place_orders() if this message is NOT just an unrelated question AND store+item+destination are ready.]"
            )
        messages: list[dict[str, Any]] = [*history, {"role": "user", "content": [{"text": model_user_text}]}]
        created_orders: list[OrderPublic] = []

        models_to_try = [settings.bedrock_model_id]
        if settings.bedrock_fallback_model_id and settings.bedrock_fallback_model_id not in models_to_try:
            models_to_try.append(settings.bedrock_fallback_model_id)

        for model_id in models_to_try:
            try:
                converse_msgs = list(messages)
                provider_label = f"bedrock:{model_id}"
                tool_calls_made: set[str] = set()
                catalog_refs: list[str] = []
                verified_prices: set[int] = set()
                for step in range(8):
                    resp = self._bedrock_client().converse(
                        modelId=model_id,
                        system=[{"text": system_prompt}],
                        messages=converse_msgs,
                        toolConfig={"tools": self._tool_specs()},
                        inferenceConfig={"maxTokens": 850, "temperature": 0.1},
                    )
                    out_msg = resp["output"]["message"]
                    converse_msgs.append(out_msg)

                    if resp.get("stopReason") != "tool_use":
                        text_parts = [b["text"] for b in out_msg.get("content", []) if "text" in b]
                        reply = _format_whatsapp_reply("\n".join(text_parts) or "How can I help with your GIKI order?")
                        if not reply:
                            reply = "How can I help with your GIKI order?"

                        # Guard 1: Prevent hallucinated "order confirmed/placed" when place_orders() never ran
                        if (
                            not created_orders
                            and "get_my_order_history" not in tool_calls_made
                            and _HALLUCINATED_CONFIRM_RE.search(reply)
                            and step < 7
                        ):
                            converse_msgs.append(
                                {
                                    "role": "user",
                                    "content": [
                                        {
                                            "text": (
                                                "VERIFICATION FAILURE: You claimed an order was placed or confirmed, "
                                                "but you did NOT call place_orders() or get_my_order_history(). "
                                                "If store, item, and GIKI destination are known, call search_catalog()/get_store_menu() -> "
                                                "get_destinations() -> place_orders() RIGHT NOW. If the user asked for order status, call get_my_order_history(). "
                                                "Otherwise state honestly what missing detail is needed."
                                            )
                                        }
                                    ],
                                }
                            )
                            continue

                        # Guard 2: Strip accidental 30-slot dumps if AI asks user for time slot instead of letting Operator pick
                        if "12:30 PM" in reply and "1:30 PM" in reply and "2:30 PM" in reply and step < 7:
                            converse_msgs.append(
                                {
                                    "role": "user",
                                    "content": [
                                        {
                                            "text": (
                                                "CORRECTION: Do NOT list 30-minute time slots to the customer. "
                                                "If store, item, and destination are ready, call place_orders() immediately "
                                                "without waiting for a time slot (Operator selects the slot on approval)."
                                            )
                                        }
                                    ],
                                }
                            )
                            continue

                        # Guard 3: Block hallucinated fake Hostel 14..50 lists
                        if re.search(r"(?:•|-|\*)\s*Hostel\s*(?:1[4-9]|[2-5]\d)\b", reply) and step < 7:
                            converse_msgs.append(
                                {
                                    "role": "user",
                                    "content": [
                                        {
                                            "text": (
                                                "CORRECTION: Hostel 14–50 DO NOT EXIST! Valid GIKI hostels are ONLY Hostel 1–13. "
                                                "Call get_destinations() and list ONLY the 10 real destinations (Senior Hostels H1-H10, "
                                                "Freshers Hostels H11 & H12, Girls Hostels GH / H13 & Medical Center, plus campus zones)."
                                            )
                                        }
                                    ],
                                }
                            )
                            continue

                        # Guard 4: Tool-output price grounding check
                        bad_prices = _find_unverified_prices(reply, verified_prices)
                        if bad_prices and step < 7:
                            converse_msgs.append(
                                {
                                    "role": "user",
                                    "content": [
                                        {
                                            "text": (
                                                f"GROUNDING ERROR: You quoted unverified price(s) {bad_prices} PKR that did NOT appear in any tool result. "
                                                "Quote ONLY exact prices returned by search_catalog(), get_store_menu(), get_destinations(), or place_orders()."
                                            )
                                        }
                                    ],
                                }
                            )
                            continue

                        # Guard 5: Prevent hallucinated "submitted your feedback/rating" when submit_feedback() never ran
                        if (
                            "submit_feedback" not in tool_calls_made
                            and (_HALLUCINATED_FEEDBACK_RE.search(reply) or (_looks_like_feedback(message) and not created_orders))
                        ):
                            if step < 7:
                                converse_msgs.append(
                                    {
                                        "role": "user",
                                        "content": [
                                            {
                                                "text": (
                                                    "VERIFICATION FAILURE: You MUST call submit_feedback() right now! "
                                                    f"If customer didn't repeat the store name, pass vendor_name='{latest_ord_vendor or 'General'}'. "
                                                    "Invoke submit_feedback(message=..., vendor_name=...) BEFORE saying feedback/rating was submitted!"
                                                )
                                            }
                                        ],
                                    }
                                )
                                continue
                            # Step limit reached without calling submit_feedback: never return a false success claim
                            if _HALLUCINATED_FEEDBACK_RE.search(reply):
                                reply = (
                                    "Your feedback could not be saved automatically yet — please send the store name, rating (1–5), "
                                    "and comment in one message so we can record it properly."
                                )

                        # Guard 6: Require real catalog/store tool calls before listing shops/menus/items
                        if (
                            step < 7
                            and not created_orders
                            and not (tool_calls_made & {"list_stores", "get_store_menu", "search_catalog", "get_destinations", "get_my_order_history", "get_my_feedback", "submit_feedback"})
                            and (_CATALOG_INTENT_RE.search(message or "") or re.search(r"(?m)^\s*(?:•|-|\*)\s+\S+", reply))
                        ):
                            converse_msgs.append(
                                {
                                    "role": "user",
                                    "content": [
                                        {
                                            "text": (
                                                "VERIFICATION FAILURE: You replied about stores, menus, or items WITHOUT calling any tool! "
                                                "NEVER guess store names! Call list_stores(), get_store_menu(), or search_catalog() RIGHT NOW and reply strictly from tool results."
                                            )
                                        }
                                    ],
                                }
                            )
                            continue

                        # Guard 7: Enforce Roman Urdu when customer switched to / wrote in Roman Urdu
                        if (
                            step < 7
                            and target_lang == "Roman Urdu"
                            and not re.search(r"\b(hai|hain|aap|batayein|kya|chah|bhej|mil|nahi|kaun|kons|kis|abhi)\b", reply.lower())
                        ):
                            converse_msgs.append(
                                {
                                    "role": "user",
                                    "content": [
                                        {
                                            "text": (
                                                "LANGUAGE CORRECTION: Customer wrote in Roman Urdu! Rewrite your reply naturally in Roman Urdu "
                                                "(e.g., using hai/hain/batayein/chahiye/mil jayega) while keeping exact store & item names and PKR prices from tools."
                                            )
                                        }
                                    ],
                                }
                            )
                            continue

                        if not created_orders and (catalog_refs or dest_hint_id):
                            self._update_draft(
                                customer_key,
                                drop_zone_id=dest_hint_id,
                                item_refs=catalog_refs or None,
                            )
                        # NEVER store [INTERNAL_*] footers inside assistant history so the model can never mimic/leak them!
                        reply = _format_whatsapp_reply(reply)
                        self._append_history(customer_key, message, reply, created_orders=created_orders)
                        return reply, provider_label, created_orders

                    # Execute tool calls
                    tool_results: list[dict[str, Any]] = []
                    for block in out_msg.get("content", []):
                        if "toolUse" in block:
                            tu = block["toolUse"]
                            tool_calls_made.add(tu["name"])
                            result_data = self._exec_tool(
                                tu["name"],
                                tu.get("input") or {},
                                customer_key=customer_key,
                                customer_alias=customer_alias,
                                masked_phone=masked_phone,
                                raw_sender_id=raw_sender_id,
                                raw_phone_digits=raw_phone_digits,
                                raw_message=message,
                                channel=channel,
                                zones=zones,
                                vendors=vendors,
                                items=items,
                                policies=policies,
                                provider_label=provider_label,
                                created_orders_out=created_orders,
                                session_dest_ids=session_dest_ids,
                                session_vendor_ids=session_vendor_ids,
                                session_any_vendor=session_any_vendor,
                                session_text=session_text_all,
                            )
                            _collect_verified_prices(tu["name"], result_data, verified_prices)
                            for entry in result_data.get("matches", []) or result_data.get("items", []):
                                if "vendor_id" in entry and "item_id" in entry:
                                    ref = f"{entry['vendor_id']}/{entry['item_id']} ({entry['name']})"
                                    if ref not in catalog_refs:
                                        catalog_refs.append(ref)
                            tool_results.append(
                                {
                                    "toolResult": {
                                        "toolUseId": tu["toolUseId"],
                                        "content": [{"json": result_data}],
                                    }
                                }
                            )
                    converse_msgs.append({"role": "user", "content": tool_results})
            except Exception as exc:
                print(f"[Agent] {model_id} failed: {exc}")

        fallback_reply = (
            "Assalam o Alaikum! Batayein kis shop ya category se kya item aur kis GIKI destination par chahiye?"
            if target_lang == "Roman Urdu"
            else "Hello! Tell us which store or category, item, and GIKI delivery destination you would like to order."
        )
        self._append_history(customer_key, message, fallback_reply, created_orders=created_orders)
        return fallback_reply, "fallback", created_orders

    def draft_rejection_reply(self, order_summary: str, reason: str, customer_alias: str) -> str:
        prompt = (
            f"Write a short, polite Roman Urdu/English WhatsApp message (1-2 sentences) to {customer_alias} explaining that "
            f"their order ({order_summary}) could not be confirmed because: {reason}. "
            "Offer an alternative store, item, or 30-min delivery slot. Never mention internal policies or exact stock numbers."
        )
        try:
            resp = self._bedrock_client().converse(
                modelId=settings.bedrock_model_id,
                messages=[{"role": "user", "content": [{"text": prompt}]}],
                inferenceConfig={"maxTokens": 120, "temperature": 0.3},
            )
            return _format_whatsapp_reply(resp["output"]["message"]["content"][0]["text"].strip())
        except Exception:
            return (
                f"Maazrat {customer_alias}, aapka order ({order_summary}) confirm nahi ho saka ({reason}). "
                "Kya aap koi aur store/item ya agla delivery slot try karna chahenge?"
            )

    def polish_rejection_reply(
        self,
        raw_note: str,
        order_summary: str,
        customer_alias: str,
        reason: str = "",
    ) -> str:
        prompt = (
            f"An Operator typed a short rough note for declining {customer_alias}'s order ({order_summary}):\n"
            f"Operator note: \"{raw_note}\"\n"
            f"Rejection category: \"{reason or 'Order could not be confirmed'}\"\n\n"
            "Rewrite this into a polite, clear, professional WhatsApp message (2-3 sentences max, matching mixed natural English/Roman Urdu campus tone) "
            "that fixes grammar/spelling, clearly explains why the order couldn't be confirmed based ONLY on the operator's note, and politely offers to adjust or reorder. "
            "Use WhatsApp *bold* only if helpful. Never invent stock numbers or unavailable discounts."
        )
        try:
            resp = self._bedrock_client().converse(
                modelId=settings.bedrock_model_id,
                messages=[{"role": "user", "content": [{"text": prompt}]}],
                inferenceConfig={"maxTokens": 180, "temperature": 0.25},
            )
            return _format_whatsapp_reply(resp["output"]["message"]["content"][0]["text"].strip())
        except Exception:
            clean = raw_note.strip() or reason or "requested item is currently unavailable"
            return (
                f"Assalam o Alaikum {customer_alias}, maazrat aapka order ({order_summary}) abhi confirm nahi ho saka ({clean}). "
                "Baraye meherbani batayein agar aap koi alternative item ya store order karna chahein."
            )


order_llm = ConversationAgent()
