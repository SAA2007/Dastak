from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from app.main import app


def main() -> None:
    with TestClient(app) as client:
        print("1. Resetting AWS state & verifying clean empty live queue, pricing & map zones...")
        r = client.post("/api/demo/reset")
        assert r.status_code == 200, r.text
        st = client.get("/api/state").json()
        assert st["orders"] == [], f"Expected clean empty orders for live presentation, got {len(st['orders'])}"
        assert st["proposed_batches"] == []
        assert st["dispatched_batches"] == []
        assert st["stats"]["active_rider_tasks"] == 0
        assert len(st["vendors"]) == 21 and len(st["items"]) == 123
        print(f"   Clean reset verified: vendors={len(st['vendors'])}, items={len(st['items'])}, pending=0, tasks=0")

        print("2. Testing Greeting, Roman Urdu Services, Menu Tool, Anti-Hallucination & Off-Topic Guardrails...")
        hi = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923001112233@c.us", "message": "hi", "channel": "simulator"},
        ).json()["created_orders"][0]
        assert hi["drop_zone_name"] == "N/A"
        assert "nova" in hi["ai_provider_used"] or "claude" in hi["ai_provider_used"], hi["ai_provider_used"]
        print(f"   Greeting handled by {hi['ai_provider_used']}")

        ur = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923001112233@c.us", "message": "Tum log kia baichtr ho?", "channel": "simulator"},
        ).json()["created_orders"][0]
        assert "raju" in ur["ai_reply_draft"].lower() or "food" in ur["ai_reply_draft"].lower(), ur["ai_reply_draft"]

        menu_raju = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923001112233@c.us", "message": "Menu for raju", "channel": "simulator"},
        ).json()["created_orders"][0]
        raju_low = menu_raju["ai_reply_draft"].lower()
        assert any(k in raju_low for k in ("biryani", "singaporian", "raju")), menu_raju["ai_reply_draft"]

        # Real-transcript fix 1: No [INTERNAL_*] leak & no "exact item ID" loop on unavailable drink at Ayan
        partial = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923001118800@c.us", "message": "Send a zinger burger with cola to h13 from ayan", "channel": "simulator"},
        ).json()["created_orders"][0]
        p_txt = partial["ai_reply_draft"]
        assert "[INTERNAL_" not in p_txt, f"Internal tag leaked! {p_txt}"
        assert "item id" not in p_txt.lower(), f"Asked customer for internal item ID! {p_txt}"

        # Real-transcript fix 2: Language switch ("hi" -> English, then "burger available hai?" -> Roman Urdu)
        lang_en = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923001118811@c.us", "message": "hi", "channel": "simulator"},
        ).json()["created_orders"][0]
        assert "assalam" not in lang_en["ai_reply_draft"].lower() or "welcome" in lang_en["ai_reply_draft"].lower()
        lang_ur = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923001118811@c.us", "message": "burger available hai?", "channel": "simulator"},
        ).json()["created_orders"][0]
        assert any(w in lang_ur["ai_reply_draft"].lower() for w in ("hai", "hain", "mil", "aap", "kons", "kaun", "chah", "mein")), lang_ur["ai_reply_draft"]

        # Real-transcript fix 3: Follow-up topic switch does not ignore question to demand destination
        client.post(
            "/api/messages/incoming",
            json={"sender_id": "923001118822@c.us", "message": "aaloo paratha chahiye kitchen cuisine se", "channel": "simulator"},
        )
        follow = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923001118822@c.us", "message": "milkpak tea bhi hai kya?", "channel": "simulator"},
        ).json()["created_orders"][0]
        assert "120" in follow["ai_reply_draft"] or "milkpak" in follow["ai_reply_draft"].lower(), follow["ai_reply_draft"]

        # Real-transcript fix 4: Different shop rates / closest store answered on-topic
        rates = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923001118833@c.us", "message": "why is everyone selling coke at different rates", "channel": "simulator"},
        ).json()["created_orders"][0]
        assert any(k in rates["ai_reply_draft"].lower() for k in ("110", "120", "general", "raju", "independent", "store")), rates["ai_reply_draft"]

        # Real-transcript fix 5: Feedback via chat even WITHOUT store name or WITH typos -> MUST actually save to DB!
        client.post(
            "/api/messages/incoming",
            json={"sender_id": "923001118844@c.us", "message": "bad coffee", "channel": "simulator"},
        )
        client.post(
            "/api/messages/incoming",
            json={"sender_id": "923001118845@c.us", "message": "bad cofeee from asrarbucjs", "channel": "simulator"},
        )
        fbs = client.get("/api/feedback").json()["feedback"]
        assert len(fbs) >= 2, f"Expected BOTH missing-vendor and typo feedback entries saved to DB, got {fbs}"
        assert any("asrarbucks" in f["vendor_name"].lower() for f in fbs), f"Expected typo 'asrarbucjs' mapped to Asrarbucks, got {fbs}"

        # Real-transcript fix 6: Uncarried energy drink ("is red bull available") never claims stocked or silently creates Coke order
        rb = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923001118846@c.us", "message": "is red bull available", "channel": "simulator"},
        ).json()
        assert rb["auto_replied"] is True
        rb_txt = rb["created_orders"][0]["ai_reply_draft"].lower()
        assert any(k in rb_txt for k in ("not", "nahi", "unavailable")), rb["created_orders"][0]["ai_reply_draft"]

        # Real-transcript fix 7: "All stores name" must list real seeded stores & never hallucinate fake store names
        stores_msg = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923001118847@c.us", "message": "All stores name", "channel": "simulator"},
        ).json()["created_orders"][0]
        s_txt = stores_msg["ai_reply_draft"].lower()
        for fake_store in ("fresh bites", "print hub", "snack shack", "campus mart", "city bakery"):
            assert fake_store not in s_txt, f"Hallucinated store {fake_store!r}: {stores_msg['ai_reply_draft']}"
        assert any(real in s_txt for real in ("cheezious", "sharjah", "ayan", "raju")), stores_msg["ai_reply_draft"]

        desi = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923001112233@c.us", "message": "Desi food?", "channel": "simulator"},
        ).json()["created_orders"][0]
        for fake in ("beef biryani", "gulab jamun", "ras malai", "fish curry", "mutton curry"):
            assert fake not in desi["ai_reply_draft"].lower(), f"Hallucinated dish {fake!r}: {desi['ai_reply_draft']}"

        fake_conf = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923001119999@c.us", "message": "Is my order confirmed?", "channel": "simulator"},
        ).json()
        assert fake_conf["auto_replied"] is True
        assert "successfully placed" not in fake_conf["created_orders"][0]["ai_reply_draft"].lower(), fake_conf["created_orders"][0]["ai_reply_draft"]

        off = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923001112233@c.us", "message": "What is 1+1", "channel": "simulator"},
        ).json()["created_orders"][0]
        assert "Rs." not in off["ai_reply_draft"] and "PKR" not in off["ai_reply_draft"]

        dot = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923001112233@c.us", "message": ".", "channel": "simulator"},
        ).json()["created_orders"][0]
        assert dot["ai_provider_used"] == "guard-empty"

        print("3. Testing Multi-Turn Flows + Typos ('Hot an soicy') + 'Any vendor' + Invalid Hostel 50...")
        s1 = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923008881122@c.us", "message": "1 zinger", "channel": "simulator"},
        ).json()
        assert s1["auto_replied"] is True
        s1_txt = s1["created_orders"][0]["ai_reply_draft"].lower()
        assert "hot & spicy" in s1_txt or "hot and spicy" in s1_txt, s1_txt

        s2 = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923008881122@c.us", "message": "From hot and spicy", "channel": "simulator"},
        ).json()
        assert s2["auto_replied"] is True

        s3 = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923008881122@c.us", "message": "H 11", "channel": "simulator"},
        ).json()
        assert s3["auto_replied"] is False, f"Expected immediate queued order (no 30-slot dump!), got: {s3}"
        assert s3["created_orders"][0]["vendor_id"] == "v_hotspicy", s3["created_orders"]
        assert s3["created_orders"][0]["drop_zone_id"] == "FRESHERS_HOSTELS"
        client.post(f"/api/orders/{s3['created_orders'][0]['order_id']}/reject", json={"reason": "Test cleanup", "send_whatsapp": False})

        # Exact user transcript case: "3 zingers hostel 11" -> "Hot an soicy"
        z1 = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923005551100@c.us", "message": "3 zingers hostel 11", "channel": "simulator"},
        ).json()
        assert z1["auto_replied"] is True
        z2 = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923005551100@c.us", "message": "Hot an soicy", "channel": "simulator"},
        ).json()
        assert z2["auto_replied"] is False, f"Expected typo 'Hot an soicy' + prior 'hostel 11' to queue order, got: {z2}"
        assert z2["created_orders"][0]["vendor_id"] == "v_hotspicy"
        assert z2["created_orders"][0]["drop_zone_id"] == "FRESHERS_HOSTELS"
        assert z2["created_orders"][0]["items"][0]["quantity"] == 3
        client.post(f"/api/orders/{z2['created_orders'][0]['order_id']}/reject", json={"reason": "Test cleanup", "send_whatsapp": False})

        # Exact user transcript case: "Hostel 50" never outputs fake Hostel 14..50 list, and "12" resolves Freshers
        h50 = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923005552200@c.us", "message": "1 ayan zinger Hostel 50", "channel": "simulator"},
        ).json()
        assert h50["auto_replied"] is True
        assert "hostel 25" not in h50["created_orders"][0]["ai_reply_draft"].lower(), h50["created_orders"][0]["ai_reply_draft"]
        h12 = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923005552200@c.us", "message": "12", "channel": "simulator"},
        ).json()
        assert h12["auto_replied"] is False, f"Expected bare '12' to resolve FRESHERS_HOSTELS, got: {h12}"
        assert h12["created_orders"][0]["drop_zone_id"] == "FRESHERS_HOSTELS"
        client.post(f"/api/orders/{h12['created_orders'][0]['order_id']}/reject", json={"reason": "Test cleanup", "send_whatsapp": False})

        # Exact user transcript case: "3 cokes plz h12. Any vendor I don't care"
        coke = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923005553300@c.us", "message": "3 cokes plz h12. Any vendor I don't care", "channel": "simulator"},
        ).json()
        assert coke["auto_replied"] is False, f"Expected 'Any vendor' Coke order to queue immediately, got: {coke}"
        assert coke["created_orders"][0]["drop_zone_id"] == "FRESHERS_HOSTELS"
        assert coke["created_orders"][0]["items"][0]["quantity"] == 3
        pol = client.post(
            f"/api/orders/{coke['created_orders'][0]['order_id']}/polish-decline",
            json={"raw_note": "coke out of stock till 9pm", "reason": "Item currently out of stock at this store"},
        )
        assert pol.status_code == 200 and len(pol.json().get("polished_reply", "")) > 15, pol.text
        client.post(f"/api/orders/{coke['created_orders'][0]['order_id']}/reject", json={"reason": "Test cleanup", "send_whatsapp": False})

        # Typo + semantic hybrid catalog test: "2 zingrs to fcse from ayan"
        typo_ord = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923005554400@c.us", "message": "2 zingrs to fcse from ayan", "channel": "simulator"},
        ).json()
        assert typo_ord["auto_replied"] is False, f"Expected typo 'zingrs' order queued, got: {typo_ord}"
        assert typo_ord["created_orders"][0]["vendor_id"] == "v_ayan"
        assert typo_ord["created_orders"][0]["drop_zone_id"] == "DEPT_WING_2"
        assert typo_ord["created_orders"][0]["items"][0]["quantity"] == 2
        client.post(f"/api/orders/{typo_ord['created_orders'][0]['order_id']}/reject", json={"reason": "Test cleanup", "send_whatsapp": False})

        print("4. Testing Stock Hold & Multi-Turn Memory ('Want to buy 5 power banks' -> 'This one to H11' -> 'Okay make it 2 to H11')...")
        t1 = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923009998877@c.us", "message": "Want to buy 5 power banks", "channel": "simulator"},
        ).json()
        assert t1["auto_replied"] is True

        t2 = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923009998877@c.us", "message": "This one to H11", "channel": "simulator"},
        ).json()
        assert t2["auto_replied"] is True, f"Expected stock shortage prompt, got {t2}"
        assert "2 left" not in t2["created_orders"][0]["ai_reply_draft"].lower()

        t3 = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923009998877@c.us", "message": "Okay make it 2 to H11", "channel": "simulator"},
        ).json()
        assert t3["auto_replied"] is False, f"Expected real order queued, got {t3}"
        o_pb = t3["created_orders"][0]
        assert o_pb["drop_zone_id"] == "FRESHERS_HOSTELS"
        assert 200 <= o_pb["est_solo_delivery_pkr"] <= 280, o_pb["est_solo_delivery_pkr"]
        client.post(f"/api/orders/{o_pb['order_id']}/reject", json={"reason": "Test cleanup", "send_whatsapp": False})

        print("5. Testing Multi-Vendor Order & Order Session Boundary...")
        mv = client.post(
            "/api/messages/incoming",
            json={
                "sender_id": "923007776655@c.us",
                "message": "Ayan se 1 zinger burger aur Raju se 1 chai flask Hostel 5 mein 9:30 PM bhej dein",
                "channel": "simulator",
            },
        ).json()
        assert mv["auto_replied"] is False, f"Expected multi-vendor order queued, got {mv}"
        vids = {o["vendor_id"] for o in mv["created_orders"]}
        assert vids == {"v_ayan", "v_raju"}, f"Expected multi-vendor ['v_ayan', 'v_raju'], got {vids}"
        for o in mv["created_orders"]:
            assert o["requested_slot"] == "9:30 PM", o["requested_slot"]
            assert o["drop_zone_id"] == "SENIOR_HOSTELS"

        # New distinct order on same sender should NOT re-order Ayan/Raju
        nxt = client.post(
            "/api/messages/incoming",
            json={
                "sender_id": "923007776655@c.us",
                "message": "Asrarbucks se 1 iced latte Faculty Club bhej dein",
                "channel": "simulator",
            },
        ).json()
        assert nxt["auto_replied"] is False, f"Expected fresh second order, got {nxt}"
        assert [o["vendor_id"] for o in nxt["created_orders"]] == ["v_asrarbucks"], nxt["created_orders"]

        print("6. Testing Auth, Password Change, OP Msg Logging, Batch Delivery Hold Release & Active Tasks Zeroing...")
        ops = client.get("/api/operators").json()["operators"]
        assert all("ibrahim" not in o["name"].lower() and o["operator_id"] != "op_3" for o in ops), ops
        bad_login = client.post("/api/operators/login", json={"username": "admin", "password": "wrong"})
        assert bad_login.status_code == 401
        ok_login = client.post("/api/operators/login", json={"username": "admin", "password": "1234"})
        assert ok_login.status_code == 200
        op2_login = client.post("/api/operators/login", json={"username": "op2", "password": "1234"})
        assert op2_login.status_code == 200
        lala_login = client.post("/api/operators/login", json={"username": "lala", "password": "1234"})
        assert lala_login.status_code == 200 and lala_login.json()["operator"]["assigned_vendor_id"] == "v_ayan"
        admin_id = ok_login.json()["operator"]["operator_id"]
        op2_id = op2_login.json()["operator"]["operator_id"]
        lala_id = lala_login.json()["operator"]["operator_id"]

        # Password change & restore
        assert client.post(f"/api/operators/{admin_id}/password", json={"current_password": "1234", "new_password": "newpass99"}).status_code == 200
        assert client.post("/api/operators/login", json={"username": "admin", "password": "newpass99"}).status_code == 200
        assert client.post(f"/api/operators/{admin_id}/password", json={"current_password": "newpass99", "new_password": "1234"}).status_code == 200

        created_op = client.post(
            "/api/operators",
            json={
                "username": "raju_lala",
                "name": "Raju Lala",
                "password": "pass1234",
                "role": "Lala",
                "assigned_vendor_id": "v_raju",
                "admin_operator_id": admin_id,
            },
        )
        assert created_op.status_code == 200, created_op.text
        new_op_id = created_op.json()["operator"]["operator_id"]
        rl_res = client.post("/api/operators/login", json={"username": "raju_lala", "password": "pass1234"})
        assert rl_res.status_code == 200 and rl_res.json()["operator"]["assigned_vendor_id"] == "v_raju"
        assert client.delete(f"/api/operators/{new_op_id}?admin_operator_id={admin_id}").status_code == 200

        # Strict RBAC: OP (customer & logistics facing) vs Lala (vendor facing for v_ayan ONLY) vs Admin
        ayan_ord = next(o for o in mv["created_orders"] if o["vendor_id"] == "v_ayan")
        raju_ord = next(o for o in mv["created_orders"] if o["vendor_id"] == "v_raju")
        assert client.patch("/api/items/itm_raju_biryani", json={"set_available": 9}, headers={"X-Operator-Id": lala_id}).status_code == 403
        assert client.patch("/api/items/itm_ayan_zinger", json={"set_available": 19}, headers={"X-Operator-Id": op2_id}).status_code == 403
        assert client.patch("/api/items/itm_ayan_zinger", json={"set_available": 19}, headers={"X-Operator-Id": lala_id}).status_code == 200
        assert client.post("/api/vendors", json={"name": "Blocked Store"}, headers={"X-Operator-Id": lala_id}).status_code == 403
        assert client.post("/api/vendors", json={"name": "Demo Chai Stand", "location_type": "INSIDE_GIKI", "zone_id": "TUC_SHOP"}, headers={"X-Operator-Id": op2_id}).status_code == 200
        assert client.post("/api/orders/" + raju_ord["order_id"] + "/approve", json={"send_whatsapp": False}, headers={"X-Operator-Id": lala_id}).status_code == 403
        assert client.post("/api/orders/" + ayan_ord["order_id"] + "/approve", json={"send_whatsapp": False}, headers={"X-Operator-Id": lala_id}).status_code == 403
        assert client.post("/api/orders/" + ayan_ord["order_id"] + "/approve", json={"send_whatsapp": False}, headers={"X-Operator-Id": op2_id}).status_code == 200
        assert client.get(f"/api/customers/{ayan_ord['customer_key']}/reveal", headers={"X-Operator-Id": lala_id}).status_code == 403
        ayan_batch = next(b for b in client.get("/api/state").json()["proposed_batches"] if b["vendor_id"] == "v_ayan")["batch_id"]
        assert client.post(f"/api/batches/dispatch?batch_id={ayan_batch}", json={"send_rider_whatsapp": False}, headers={"X-Operator-Id": lala_id}).status_code == 200
        assert client.post(f"/api/batches/{ayan_batch}/stops/{ayan_ord['order_id']}/deliver", headers={"X-Operator-Id": lala_id}).status_code == 403
        assert client.post(f"/api/batches/{ayan_batch}/stops/{ayan_ord['order_id']}/deliver", headers={"X-Operator-Id": op2_id}).status_code == 200
        assert client.post("/api/demo/reset", headers={"X-Operator-Id": op2_id}).status_code == 403

        # End-to-end order lifecycle: fixed Rs. 60 inside GIKI -> approve -> dispatch -> deliver -> stock_confirmed cleared & active_rider_tasks == 0
        ord_id = nxt["created_orders"][0]["order_id"]
        item_id = nxt["created_orders"][0]["items"][0]["item_id"]
        cust_key = nxt["created_orders"][0]["customer_key"]
        assert nxt["created_orders"][0]["est_solo_delivery_pkr"] == 60
        assert client.post(f"/api/orders/{ord_id}/approve", json={"send_whatsapp": False}, headers={"X-Operator-Id": op2_id}).status_code == 200
        st_app = client.get("/api/state").json()
        assert next(i for i in st_app["items"] if i["item_id"] == item_id)["stock_confirmed"] >= 1
        batch_id = next(b for b in st_app["proposed_batches"] if b["vendor_id"] == "v_asrarbucks")["batch_id"]
        assert client.post(f"/api/batches/dispatch?batch_id={batch_id}", json={"send_rider_whatsapp": False}, headers={"X-Operator-Id": op2_id}).status_code == 200
        assert client.get("/api/state").json()["stats"]["active_rider_tasks"] == 1
        assert client.post(f"/api/batches/{batch_id}/stops/{ord_id}/deliver", headers={"X-Operator-Id": op2_id}).status_code == 200
        st_done = client.get("/api/state").json()
        assert st_done["stats"]["active_rider_tasks"] == 0
        assert next(i for i in st_done["items"] if i["item_id"] == item_id)["stock_confirmed"] == 0

        # Operator custom message logged cleanly into customer thread & history
        opm_res = client.post(
            f"/api/customers/{cust_key}/notify",
            json={"message": "Aapka order gate ke bahar pahunch gaya hai", "operator_name": "Operator 1 (Admin)"},
        )
        assert opm_res.status_code == 200
        assert opm_res.json()["message_log"]["status"] == "OP_MESSAGE"
        st_opm = client.get("/api/state").json()
        assert any(o["order_id"] == opm_res.json()["message_log"]["order_id"] for o in st_opm["orders"])

        assert client.patch("/api/items/itm_kc_fried_anda", json={"set_available": 42, "price_pkr": 55}, headers={"X-Operator-Id": admin_id}).json()["item"]["stock_available"] == 42
        assert client.post("/api/messages/voice-or-call", json={"sender_id": "923001118855@c.us", "event_type": "VOICE_NOTE", "reply_sent": "Text only"}).status_code == 200

        hist = client.post(
            "/api/messages/incoming",
            json={"sender_id": "923007776655@c.us", "message": "Send order history", "channel": "simulator"},
        ).json()["created_orders"][0]
        assert mv["created_orders"][0]["order_id"] in hist["ai_reply_draft"]

        print("7. Restoring clean empty queue for live presentation & verifying no-store HTML headers...")
        client.post("/api/demo/reset")
        root_resp = client.get("/")
        if root_resp.status_code == 200 and "text/html" in root_resp.headers.get("content-type", ""):
            assert "no-store" in root_resp.headers.get("cache-control", "").lower(), root_resp.headers
        print("ALL CLEANUP, PRICING, HOLD-RELEASE, FEEDBACK, AUTH & PRESENTATION TESTS PASSED!")


if __name__ == "__main__":
    main()
