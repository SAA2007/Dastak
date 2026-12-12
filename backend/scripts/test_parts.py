from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.aws_store import InsufficientStockError, store
from app.batcher import BUILDING_PIN_COORDS, _compute_batch_economics, calculate_delivery_fee_pkr, compute_batches
from app.llm import (
    _HALLUCINATED_FEEDBACK_RE,
    ConversationAgent,
    _collect_verified_prices,
    _detect_reply_language,
    _extract_qty_hint,
    _find_unverified_prices,
    _format_whatsapp_reply,
    _is_followup_question,
    _looks_like_feedback,
    _match_vendor_in_text,
    detect_explicit_zone_id,
)
from app.models import FeedbackItem, OrderLineItem, VehicleType
from app.rag import rag_engine
from app.seed import ITEMS, OPERATORS, POLICIES, VENDORS, ZONES, build_initial_orders, build_test_sample_orders


def test_part_1_rag() -> None:
    print("[Part 1] Testing Hybrid RRF RAG + Min-Score Cutoff + Semantic Catalog...")
    warmed = rag_engine.warm_embeddings(POLICIES, ITEMS)
    assert warmed >= len(POLICIES) + len(ITEMS), f"Expected all docs warmed, got {warmed}"

    # 1a. Private INTERNAL policy must never leak when include_internal=False
    pub_hits = rag_engine.retrieve("internal stock hold exact counts operator secret", POLICIES, include_internal=False)
    assert all(p.visibility == "PUBLIC" for p, _ in pub_hits)
    int_hits = rag_engine.retrieve("internal stock hold exact counts operator secret", POLICIES, include_internal=True)
    assert any(p.policy_id == "pol_internal_ops" for p, _ in int_hits)

    # 1b. Irrelevant query returns empty instead of 0.09 noise
    noise_hits = rag_engine.retrieve("quantum thermodynamics eigenvalue", POLICIES, include_internal=False)
    assert noise_hits == [], f"Expected cutoff to block noise, got {noise_hits}"

    # 1c. Fuzzy typo item matching ("zingr", "parata roll")
    typo_zinger = rag_engine.retrieve_items_hybrid("zingr", ITEMS)
    assert any("Zinger" in i.name for i, _ in typo_zinger), typo_zinger
    typo_paratha = rag_engine.retrieve_items_hybrid("parata roll", ITEMS)
    assert any("Paratha Roll" in i.name for i, _ in typo_paratha), typo_paratha

    # 1d. Semantic conceptual match ("chocolate dessert")
    sem_sweet = rag_engine.retrieve_items_hybrid("sweet chocolate dessert brownie", ITEMS)
    assert any("Brookie" in i.name for i, _ in sem_sweet[:3]), sem_sweet

    # 1e. Real updated menus, nearby Topi/Ghazi/Swabi spots & Kitchen Cuisine hours
    vids = {v.vendor_id for v in VENDORS}
    assert "v_dastarkhwan" not in vids, "GIKI Dastarkhwan must be removed"
    assert {
        "v_onebite",
        "v_papachinos",
        "v_kitchen_cuisine",
        "v_hotspicy",
        "v_ayan",
        "v_raju",
        "v_sharjah",
        "v_italian_pizza",
        "v_new_kabul",
        "v_tahir_khan",
        "v_cheezious",
    } <= vids
    kc = next(v for v in VENDORS if v.vendor_id == "v_kitchen_cuisine")
    assert kc.solo_fee_pkr == 60 and kc.open_hour_pkt == 7 and kc.close_hour_pkt == 12
    assert any(i.item_id == "itm_cz_bazinga" and i.price_pkr == 540 for i in ITEMS)
    assert any(i.item_id == "itm_tk_fish" and i.price_pkr == 1600 for i in ITEMS)
    kc_items = [i for i in ITEMS if i.vendor_id == "v_kitchen_cuisine"]
    assert any(i.name == "Aaloo Paratha" and i.price_pkr == 200 for i in kc_items)
    assert any(i.name == "MilkPak Tea" and i.price_pkr == 120 for i in kc_items)
    assert not any("Grill Burger" in i.name for i in kc_items)
    print("   Part 1 PASSED!")


def test_part_2_batcher_economics() -> None:
    print("[Part 2] Testing Fixed Inside Rate (Rs. 60), Outside Round-Trip Rate, No Discount & Map Coords...")
    assert build_initial_orders() == [], "Clean live seed should start with 0 pre-confirmed orders"

    solo_in = _compute_batch_economics(60, 60, 1, VehicleType.E_BIKE, "INSIDE_GIKI")
    assert solo_in[0] == 60 and solo_in[1] == 10 and solo_in[2] == 50 and solo_in[4] == 0

    batched_out = _compute_batch_economics(720, 240, 3, VehicleType.MOTORBIKE, "OUTSIDE_GIKI")
    batched_cost, plat_fee, rider_pay, per_order, savings, _pct = batched_out
    assert batched_cost == 720 == plat_fee + rider_pay
    assert plat_fee == 50 and rider_pay == 670 and per_order == 240 and savings == 0

    vendors_map = {v.vendor_id: v for v in VENDORS}
    zones_map = {z.zone_id: z for z in ZONES}
    items_map = {i.item_id: i for i in ITEMS}

    in_fee, _ = calculate_delivery_fee_pkr("INSIDE_GIKI", zones_map["TUC_SHOP"].lat, zones_map["TUC_SHOP"].lng, zones_map["FRESHERS_HOSTELS"])
    out_fee, rt_km = calculate_delivery_fee_pkr("OUTSIDE_GIKI", zones_map["TOPI_BAZAAR"].lat, zones_map["TOPI_BAZAAR"].lng, zones_map["FRESHERS_HOSTELS"])
    assert in_fee == 60 and out_fee >= 180 and rt_km > 3.0

    batches = compute_batches(build_test_sample_orders(), vendors_map, zones_map, items_map)
    topi = next(b for b in batches if b.vendor_location_type == "OUTSIDE_GIKI")
    coords = {(round(s.lat, 6), round(s.lng, 6)) for s in topi.stops}
    assert len(coords) == 3, f"Expected 3 unique stop pins (H4, H9, H11), got {coords}"
    assert len(topi.route_coords) >= 4
    assert topi.recommended_reason

    # Hostel 11 & 12 strictly north (above) Hostel 8
    assert BUILDING_PIN_COORDS["hostel 11"][0] > BUILDING_PIN_COORDS["hostel 8"][0]
    assert BUILDING_PIN_COORDS["hostel 12"][0] > BUILDING_PIN_COORDS["hostel 8"][0]
    fresher_z = next(z for z in ZONES if z.zone_id == "FRESHERS_HOSTELS")
    assert fresher_z.lat > BUILDING_PIN_COORDS["hostel 8"][0]
    print("   Part 2 PASSED!")


def test_part_3_fsm_and_guards() -> None:
    print("[Part 3] Testing Hybrid FSM DraftCart, Zone Parser, Fuzzy Vendor & Price Guard...")
    valid_dests = {z.zone_id for z in ZONES if z.zone_type == "DESTINATION"}
    assert detect_explicit_zone_id("h 11", valid_dests) == "FRESHERS_HOSTELS"
    assert detect_explicit_zone_id("12", valid_dests) == "FRESHERS_HOSTELS"
    assert detect_explicit_zone_id("13", valid_dests) == "GIRLS_HOSTELS_MC"
    assert detect_explicit_zone_id("Hostel 5", valid_dests) == "SENIOR_HOSTELS"
    assert detect_explicit_zone_id("Hostel 50", valid_dests) is None
    assert detect_explicit_zone_id("3 zingers", valid_dests) is None

    assert _match_vendor_in_text("Hot an soicy", VENDORS).vendor_id == "v_hotspicy"
    assert _extract_qty_hint("3 zingers hostel 11") == 3
    assert _extract_qty_hint("Want 5 power banks 10000 mah") == 5
    assert _extract_qty_hint("h11") is None

    # Price grounding check
    verified: set[int] = set()
    _collect_verified_prices("search_catalog", {"matches": [{"price_pkr": 480, "name": "Pizza (XL 1500)"}]}, verified)
    assert 1500 in verified
    assert _find_unverified_prices("Total *PKR 1440* (each 480 PKR)", verified) == []
    assert _find_unverified_prices("Burger costs PKR 999 today", verified) == [999]

    # Language switching + leak scrubber + follow-up question detector
    assert _detect_reply_language("hi", None) == "English"
    assert _detect_reply_language("burger available hai?", "English") == "Roman Urdu"
    assert _detect_reply_language("12", "Roman Urdu") == "Roman Urdu"
    assert _detect_reply_language("why is everyone selling coke at different rates", "Roman Urdu") == "English"
    assert _is_followup_question("milkpak tea bhi hai kya?") is True
    assert _looks_like_feedback("bad cofeee from asrarbucjs") is True
    assert _looks_like_feedback("terrible service 1 star") is True
    assert _looks_like_feedback("I want to rate it as great coffee 5") is True
    assert _looks_like_feedback("i want to give a feedback") is False
    assert _HALLUCINATED_FEEDBACK_RE.search("Thank you! I have submitted your complaint.")
    assert _HALLUCINATED_FEEDBACK_RE.search("Thank you! Your rating of 5 stars for Asrarbucks has been submitted.")
    scrubbed = _format_whatsapp_reply("Hello!\n\n[INTERNAL_CATALOG_REFS: v_raju/itm_raju_coke]\n[INTERNAL_DEST_REF: H12]")
    assert "[INTERNAL_" not in scrubbed and scrubbed == "Hello!"

    # Hybrid FSM stage progression + boundary reset + TTL reset
    agent = ConversationAgent()
    d1 = agent._update_draft("CUST-T", qty_hint=3, drop_zone_id="FRESHERS_HOSTELS", item_refs=["v_hotspicy/itm_hs_zinger"])
    assert d1["stage"] == "AWAITING_STORE"
    d2 = agent._update_draft("CUST-T", vendor=next(v for v in VENDORS if v.vendor_id == "v_hotspicy"))
    assert d2["stage"] == "READY"
    agent._append_history("CUST-T", "Hot an soicy", "queued", created_orders=[build_test_sample_orders()[0]])
    assert agent.get_draft_state("CUST-T") == {}
    agent._update_draft("CUST-TTL", qty_hint=2)
    agent._history_last_at["CUST-TTL"] = datetime.now(timezone.utc) - timedelta(minutes=25)
    assert agent._get_history("CUST-TTL") == []
    assert agent.get_draft_state("CUST-TTL") == {}
    print("   Part 3 PASSED!")


def test_part_4_dynamodb_atomic_holds() -> None:
    print("[Part 4] Testing DynamoDB Atomic Stock Reserve & Release...")
    store.ensure_infrastructure()
    pb = next(i for i in store.list_items() if i.item_id == "itm_topi_powerbank")
    orig_avail = pb.stock_available
    line_too_many = [
        OrderLineItem(
            item_id=pb.item_id,
            item_name=pb.name,
            vendor_id=pb.vendor_id,
            quantity=orig_avail + 5,
            unit_price_pkr=pb.price_pkr,
            weight_kg=1.0,
            line_total_pkr=pb.price_pkr * (orig_avail + 5),
        )
    ]
    threw = False
    try:
        store.reserve_items_atomic(line_too_many)
    except InsufficientStockError:
        threw = True
    assert threw, "Expected InsufficientStockError for overbooking"
    # Verify atomic reserve + release cleanly restores exact stock
    one = [
        OrderLineItem(
            item_id=pb.item_id,
            item_name=pb.name,
            vendor_id=pb.vendor_id,
            quantity=1,
            unit_price_pkr=pb.price_pkr,
            weight_kg=pb.weight_kg,
            line_total_pkr=pb.price_pkr,
        )
    ]
    store.reserve_items_atomic(one)
    mid = next(i for i in store.list_items() if i.item_id == "itm_topi_powerbank")
    assert mid.stock_available == orig_avail - 1
    store._confirm_line_items(one)
    conf_itm = next(i for i in store.list_items() if i.item_id == "itm_topi_powerbank")
    assert conf_itm.stock_confirmed == pb.stock_confirmed + 1
    store._complete_line_items(one)
    done_itm = next(i for i in store.list_items() if i.item_id == "itm_topi_powerbank")
    assert done_itm.stock_confirmed == pb.stock_confirmed
    store.adjust_item("itm_topi_powerbank", set_available=orig_avail)

    # Custom stock set/adjust + operators (Admin, Operator, Lala; no op_3 Ibrahim) + feedback roundtrip
    assert len(OPERATORS) == 3 and all(op.operator_id != "op_3" for op in OPERATORS)
    lala_op = next(op for op in OPERATORS if op.role == "Lala")
    assert lala_op.username == "lala" and lala_op.assigned_vendor_id == "v_ayan"
    adj = store.adjust_item("itm_topi_powerbank", set_available=orig_avail + 3)
    assert adj.stock_available == orig_avail + 3
    store.adjust_item("itm_topi_powerbank", set_available=orig_avail)
    fb = FeedbackItem(
        feedback_id="FB-TEST01",
        customer_key="CUST-T",
        customer_alias="Test Student",
        vendor_name="Ayan (Tuc)",
        rating=5,
        category="Service",
        message="Fast test delivery",
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    store.save_feedback(fb)
    assert any(f.feedback_id == "FB-TEST01" for f in store.list_feedback())
    print("   Part 4 PASSED!")


def main() -> None:
    test_part_1_rag()
    test_part_2_batcher_economics()
    test_part_3_fsm_and_guards()
    test_part_4_dynamodb_atomic_holds()
    print("ALL 4 COMPONENT TEST SUITES PASSED!")


if __name__ == "__main__":
    main()
