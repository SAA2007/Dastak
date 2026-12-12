from __future__ import annotations

import hashlib
import math
import re
from collections import defaultdict
from datetime import datetime, timezone

import httpx

from app.models import (
    BatchStop,
    DeliveryBatch,
    InventoryItem,
    OrderPublic,
    OrderStatus,
    VehicleType,
    Vendor,
    Zone,
)

VEHICLE_LABELS = {
    VehicleType.ON_FOOT: "On-Foot Runner (<=4 kg)",
    VehicleType.E_BIKE: "Campus E-Bike (<=15 kg)",
    VehicleType.MOTORBIKE: "Motorbike Rider (<=35 kg)",
    VehicleType.LOADER_VAN: "Loader / Suzuki Van (>35 kg)",
}

VEHICLE_SPEED_KMH = {
    VehicleType.ON_FOOT: 4.8,
    VehicleType.E_BIKE: 16.0,
    VehicleType.MOTORBIKE: 26.0,
    VehicleType.LOADER_VAN: 20.0,
}

VEHICLE_COST_MULTIPLIER = {
    VehicleType.ON_FOOT: 0.75,
    VehicleType.E_BIKE: 1.0,
    VehicleType.MOTORBIKE: 1.15,
    VehicleType.LOADER_VAN: 1.85,
}

# Exact OSM building coordinates for individual hostels/landmarks inside grouped zones
BUILDING_PIN_COORDS: dict[str, tuple[float, float]] = {
    "hostel 1": (34.069164, 72.640264),
    "hostel 2": (34.069108, 72.639495),
    "hostel 3": (34.069716, 72.640217),
    "hostel 4": (34.069635, 72.639428),
    "hostel 5": (34.070293, 72.640149),
    "hostel 6": (34.070231, 72.639388),
    "hostel 7": (34.071861, 72.646489),
    "hostel 8": (34.070332, 72.641138),
    "hostel 9": (34.068644, 72.640210),
    "hostel 10": (34.068555, 72.639502),
    "hostel 11": (34.071050, 72.641020),
    "hostel 12": (34.071420, 72.641280),
    "hostel 13": (34.072340, 72.646091),
    "medical": (34.071448, 72.646647),
    "tennis": (34.068189, 72.642621),
    "sports": (34.067767, 72.639596),
    "fcse": (34.069049, 72.643274),
    "acb": (34.070505, 72.642747),
    "fme": (34.069349, 72.644958),
    "fmce": (34.070150, 72.645568),
    "incubation": (34.071510, 72.645135),
    "brabers": (34.071510, 72.645135),
    "auditorium": (34.069917, 72.643949),
    "faculty club": (34.072490, 72.642523),
    "admin": (34.068164, 72.643522),
    "main gate": (34.068148, 72.644350),
}

_ROUTE_CACHE: dict[str, tuple[float, list[list[float]], str]] = {}


def _resolve_stop_coords(order: OrderPublic, zone: Zone, seen_coords: dict[tuple[float, float], int]) -> tuple[float, float]:
    low = f"{order.room_or_landmark} {order.raw_message}".lower()
    lat, lng = zone.lat, zone.lng
    for key, coords in BUILDING_PIN_COORDS.items():
        if re.search(rf"\b{re.escape(key)}\b", low):
            lat, lng = coords
            break
    # Offset overlapping stops slightly (~18m) so numbered pins never cover each other
    rounded = (round(lat, 5), round(lng, 5))
    count = seen_coords.get(rounded, 0)
    seen_coords[rounded] = count + 1
    if count > 0:
        angle = count * 1.4
        lat = round(lat + 0.00018 * math.cos(angle), 6)
        lng = round(lng + 0.00018 * math.sin(angle), 6)
    return lat, lng


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _fetch_osrm_route(waypoints: list[tuple[float, float]]) -> tuple[float, list[list[float]], str]:
    """
    Fetches OSRM road geometry and connects exact hub/building door pins cleanly
    so there are zero floating/disconnected road stubs on the map.
    """
    if len(waypoints) < 2:
        return 0.0, [[lat, lng] for lat, lng in waypoints], "single-point"

    key = "|".join(f"{lat:.5f},{lng:.5f}" for lat, lng in waypoints)
    if key in _ROUTE_CACHE:
        return _ROUTE_CACHE[key]

    coords_param = ";".join(f"{lng:.6f},{lat:.6f}" for lat, lng in waypoints)
    url = f"https://router.project-osrm.org/route/v1/driving/{coords_param}"
    try:
        resp = httpx.get(url, params={"overview": "full", "geometries": "geojson"}, timeout=4.0)
        if resp.status_code == 200:
            data = resp.json()
            routes = data.get("routes") or []
            if routes:
                rt = routes[0]
                road_pts = [[round(pt[1], 6), round(pt[0], 6)] for pt in rt["geometry"]["coordinates"]]
                # Anchor exact start hub & end stop + pass through intermediate stops smoothly
                anchored: list[list[float]] = [[round(waypoints[0][0], 6), round(waypoints[0][1], 6)]]
                anchored.extend(road_pts)
                end_pt = [round(waypoints[-1][0], 6), round(waypoints[-1][1], 6)]
                if anchored[-1] != end_pt:
                    anchored.append(end_pt)
                dist_km = max(0.1, round(float(rt["distance"]) / 1000.0, 2))
                result = (dist_km, anchored, "osrm-roads")
                _ROUTE_CACHE[key] = result
                return result
    except Exception:
        pass

    dist_km = 0.0
    for idx in range(len(waypoints) - 1):
        dist_km += _haversine_km(*waypoints[idx], *waypoints[idx + 1]) * 1.25
    dist_km = max(0.1, round(dist_km, 2))
    fallback = (dist_km, [[round(lat, 6), round(lng, 6)] for lat, lng in waypoints], "campus-graph")
    _ROUTE_CACHE[key] = fallback
    return fallback


def pick_vehicle(
    total_weight_kg: float,
    vendor_location_type: str,
    has_fragile: bool,
    zone_ids: list[str],
) -> VehicleType:
    if total_weight_kg > 35.0:
        return VehicleType.LOADER_VAN
    if vendor_location_type == "OUTSIDE_GIKI" or "TOPI_BAZAAR" in zone_ids or "FACULTY_CLUB" in zone_ids:
        return VehicleType.MOTORBIKE if total_weight_kg <= 35.0 else VehicleType.LOADER_VAN
    if total_weight_kg > 15.0:
        return VehicleType.MOTORBIKE
    central_walk = {
        "TUC_SHOP",
        "AUDITORIUM_CAFE",
        "DEPT_WING_1",
        "DEPT_WING_2",
        "BB_INCUBATION",
        "ADMIN_MAIN_GATE",
    }
    if total_weight_kg <= 3.5 and not has_fragile and all(z in central_walk for z in zone_ids):
        return VehicleType.ON_FOOT
    return VehicleType.E_BIKE


def _nearest_neighbor_route(
    orders: list[OrderPublic],
    zones_by_id: dict[str, Zone],
    hub_zone: Zone,
) -> list[OrderPublic]:
    remaining = list(orders)
    ordered: list[OrderPublic] = []
    cur_lat, cur_lng = hub_zone.lat, hub_zone.lng
    while remaining:
        nxt = min(
            remaining,
            key=lambda o: _haversine_km(
                cur_lat,
                cur_lng,
                zones_by_id.get(o.drop_zone_id, hub_zone).lat,
                zones_by_id.get(o.drop_zone_id, hub_zone).lng,
            ),
        )
        ordered.append(nxt)
        remaining.remove(nxt)
        z = zones_by_id.get(nxt.drop_zone_id, hub_zone)
        cur_lat, cur_lng = z.lat, z.lng
    return ordered


INSIDE_GIKI_FLAT_FEE_PKR = 60


def calculate_delivery_fee_pkr(
    vendor_location_type: str,
    hub_lat: float,
    hub_lng: float,
    drop_zone: Zone,
) -> tuple[int, float]:
    """
    Team delivery pricing model:
    - Inside GIKI (store inside GIKI -> drop inside GIKI): fixed Rs. 60 flat rate.
    - Outside GIKI (either pickup or drop outside GIKI): round-trip road distance rate
      from GIKI out to the outside location and back (base Rs. 60 + Rs. 40/km round-trip).
    Returns (fee_pkr, round_trip_km).
    """
    direct_km = _haversine_km(hub_lat, hub_lng, drop_zone.lat, drop_zone.lng)
    one_way_road_km = round(direct_km * 1.25, 2)
    round_trip_km = round(one_way_road_km * 2.0, 2)
    if vendor_location_type == "INSIDE_GIKI" and drop_zone.region_group == "INSIDE_GIKI":
        return INSIDE_GIKI_FLAT_FEE_PKR, round_trip_km
    effective_rt = max(2.0, round_trip_km)
    fee = int(round((60.0 + effective_rt * 40.0) / 10.0) * 10)
    return max(140, fee), round_trip_km


def _compute_batch_economics(
    solo_total: int,
    base_fee: int,
    stop_count: int,
    vehicle: VehicleType,
    vendor_loc: str,
) -> tuple[int, int, int, int, int, float]:
    """
    Team batching economics:
    - No batching discount for customers: each order pays the standard delivery fee
      (fixed Rs. 60 inside GIKI, round-trip distance fee outside GIKI).
    - Karobar Desk keeps a small per-order/batch service fee (Rs. 10/order inside GIKI,
      Rs. 30 + Rs. 10/extra order outside GIKI).
    - Combining stops eliminates duplicate trips and increases rider payout for one run.
    """
    platform_fee = (10 * max(1, stop_count)) if vendor_loc == "INSIDE_GIKI" else (30 + max(0, stop_count - 1) * 10)
    batched_cost = max(0, solo_total)
    rider_payout = max(0, batched_cost - platform_fee)
    per_order_fee = int(round(batched_cost / max(1, stop_count))) if stop_count > 0 else base_fee
    savings = 0
    savings_pct = 0.0
    return batched_cost, platform_fee, rider_payout, per_order_fee, savings, savings_pct


def compute_batches(
    orders: list[OrderPublic],
    vendors_by_id: dict[str, Vendor],
    zones_by_id: dict[str, Zone],
    items_by_id: dict[str, InventoryItem],
) -> list[DeliveryBatch]:
    eligible = [o for o in orders if o.status == OrderStatus.APPROVED]
    if not eligible:
        return []

    groups: dict[tuple[str, str], list[OrderPublic]] = defaultdict(list)
    for order in eligible:
        groups[(order.vendor_id, order.requested_slot)].append(order)

    default_hub = zones_by_id.get("TUC_SHOP") or next(iter(zones_by_id.values()))
    batches: list[DeliveryBatch] = []

    for (vendor_id, time_slot), group_orders in groups.items():
        vendor = vendors_by_id.get(vendor_id)
        vendor_name = vendor.name if vendor else group_orders[0].vendor_name
        vendor_loc = vendor.location_type if vendor else "INSIDE_GIKI"
        hub_zone = zones_by_id.get(vendor.zone_id if vendor else "TUC_SHOP", default_hub)

        routed = _nearest_neighbor_route(group_orders, zones_by_id, hub_zone)
        total_weight = round(sum(o.total_weight_kg for o in routed), 2)
        has_fragile = any(
            items_by_id.get(li.item_id) and items_by_id[li.item_id].fragile
            for o in routed
            for li in o.items
        )
        zone_ids = [o.drop_zone_id for o in routed]
        vehicle = pick_vehicle(total_weight, vendor_loc, has_fragile, zone_ids)

        seen_coords: dict[tuple[float, float], int] = {}
        stop_coords_list: list[tuple[float, float]] = []
        for o in routed:
            z = zones_by_id.get(o.drop_zone_id, default_hub)
            stop_coords_list.append(_resolve_stop_coords(o, z, seen_coords))

        waypoints: list[tuple[float, float]] = [(hub_zone.lat, hub_zone.lng)]
        for pt in stop_coords_list:
            if pt != waypoints[-1]:
                waypoints.append(pt)

        dist_km, route_coords, route_source = _fetch_osrm_route(waypoints)
        speed = VEHICLE_SPEED_KMH[vehicle]
        gate_buffer = 4 if vendor_loc == "OUTSIDE_GIKI" else 0
        est_mins = max(3, int(round((dist_km / speed) * 60.0 + len(routed) * 2 + gate_buffer)))

        solo_total = 0
        for o in routed:
            dz = zones_by_id.get(o.drop_zone_id, default_hub)
            calc_fee, _rt_km = calculate_delivery_fee_pkr(vendor_loc, hub_zone.lat, hub_zone.lng, dz)
            solo_total += o.est_solo_delivery_pkr if o.est_solo_delivery_pkr > 0 else calc_fee
        base_fee = vendor.base_batch_fee_pkr if vendor else INSIDE_GIKI_FLAT_FEE_PKR
        batched_cost, platform_fee, rider_payout, per_order_fee, savings, savings_pct = _compute_batch_economics(
            solo_total, base_fee, len(routed), vehicle, vendor_loc
        )

        stops: list[BatchStop] = []
        rider_lines = [
            f"*DISPATCH MANIFEST ({vendor_name})*",
            f"Slot: {time_slot} | Vehicle: {VEHICLE_LABELS[vehicle]}",
            f"Route: {dist_km} km (~{est_mins} min) | Rider Payout: Rs. {rider_payout} | Fee/Order: Rs. {per_order_fee}",
            "--- STOPS ---",
        ]
        for idx, (o, (slat, slng)) in enumerate(zip(routed, stop_coords_list), start=1):
            items_summary = ", ".join(f"{li.quantity}x {li.item_name}" for li in o.items) or "Custom item"
            stops.append(
                BatchStop(
                    stop_number=idx,
                    order_id=o.order_id,
                    customer_key=o.customer_key,
                    customer_alias=o.customer_alias,
                    customer_phone_masked=o.customer_phone_masked,
                    drop_zone_id=o.drop_zone_id,
                    drop_zone_name=o.drop_zone_name,
                    room_or_landmark=o.room_or_landmark or o.drop_zone_name,
                    items_summary=items_summary,
                    subtotal_pkr=o.subtotal_pkr,
                    split_delivery_pkr=per_order_fee,
                    weight_kg=o.total_weight_kg,
                    lat=slat,
                    lng=slng,
                )
            )
            rider_lines.append(
                f"{idx}. [{o.drop_zone_name}] {o.room_or_landmark or '-'} | {o.customer_alias} ({o.customer_phone_masked}) | "
                f"{items_summary} | Collect COD: Rs. {o.subtotal_pkr + per_order_fee}"
            )

        clusters = sorted({zones_by_id.get(o.drop_zone_id, default_hub).cluster for o in routed})
        sig = f"{vendor_id}|{time_slot}|{','.join(sorted(o.order_id for o in routed))}"
        det_id = hashlib.sha1(sig.encode("utf-8")).hexdigest()[:6].upper()
        default_rider = (
            "Rider 2 — Bilal (Topi Motorbike)"
            if vendor_loc == "OUTSIDE_GIKI"
            else ("Rider 3 — Usman (Loader Van)" if vehicle == VehicleType.LOADER_VAN else "Rider 1 — Ali (Campus E-Bike)")
        )
        rec_reason = (
            f"Combines {len(routed)} {vendor_name} stops on 1 {dist_km} km road run (~{est_mins} min) "
            f"via {VEHICLE_LABELS[vehicle]} — standard Rs. {per_order_fee}/order, Rs. {rider_payout} rider, Rs. {platform_fee} platform fee."
            if len(routed) >= 2
            else f"Optimal vehicle ({VEHICLE_LABELS[vehicle]}) for {total_weight} kg over {dist_km} km (~{est_mins} min) — Rs. {per_order_fee} standard fee."
        )
        batches.append(
            DeliveryBatch(
                batch_id=f"BCH-{det_id}",
                vendor_id=vendor_id,
                vendor_name=vendor_name,
                vendor_location_type=vendor_loc,
                time_slot=time_slot,
                zone_cluster=" -> ".join(clusters),
                vehicle_type=vehicle,
                vehicle_label=VEHICLE_LABELS[vehicle],
                assigned_rider=default_rider,
                order_ids=[o.order_id for o in routed],
                stops=stops,
                total_weight_kg=total_weight,
                total_distance_km=dist_km,
                est_travel_mins=est_mins,
                route_coords=route_coords,
                routing_source=route_source,
                solo_cost_total_pkr=solo_total,
                batched_cost_pkr=batched_cost,
                platform_fee_pkr=platform_fee,
                rider_payout_pkr=rider_payout,
                savings_pkr=savings,
                savings_pct=savings_pct,
                per_order_delivery_pkr=per_order_fee,
                rider_whatsapp_text="\n".join(rider_lines),
                recommended_reason=rec_reason,
                status="PROPOSED",
                created_at=datetime.now(timezone.utc).isoformat(),
            )
        )

    return sorted(batches, key=lambda b: (-len(b.order_ids), -b.batched_cost_pkr))


def recalculate_batch_for_override(
    batch: DeliveryBatch,
    vehicle_override: VehicleType | None,
    time_slot_override: str | None,
    vendor: Vendor | None,
) -> DeliveryBatch:
    vehicle = vehicle_override or batch.vehicle_type
    time_slot = time_slot_override or batch.time_slot
    base_fee = vendor.base_batch_fee_pkr if vendor else 100
    batched_cost, platform_fee, rider_payout, per_order_fee, savings, savings_pct = _compute_batch_economics(
        batch.solo_cost_total_pkr, base_fee, len(batch.stops), vehicle, batch.vendor_location_type
    )

    gate_buffer = 4 if batch.vendor_location_type == "OUTSIDE_GIKI" else 0
    est_mins = max(3, int(round((batch.total_distance_km / VEHICLE_SPEED_KMH[vehicle]) * 60.0 + len(batch.stops) * 2 + gate_buffer)))

    updated_stops = [s.model_copy(update={"split_delivery_pkr": per_order_fee}) for s in batch.stops]
    rider_lines = [
        f"*DISPATCH MANIFEST ({batch.vendor_name})*",
        f"Slot: {time_slot} | Vehicle: {VEHICLE_LABELS[vehicle]}",
        f"Route: {batch.total_distance_km} km (~{est_mins} min) | Rider Payout: Rs. {rider_payout} | Fee/Order: Rs. {per_order_fee}",
        "--- STOPS ---",
    ]
    for s in updated_stops:
        rider_lines.append(
            f"{s.stop_number}. [{s.drop_zone_name}] {s.room_or_landmark} | {s.customer_alias} ({s.customer_phone_masked}) | "
            f"{s.items_summary} | Collect COD: Rs. {s.subtotal_pkr + per_order_fee}"
        )

    return batch.model_copy(
        update={
            "vehicle_type": vehicle,
            "vehicle_label": VEHICLE_LABELS[vehicle],
            "time_slot": time_slot,
            "est_travel_mins": est_mins,
            "batched_cost_pkr": batched_cost,
            "platform_fee_pkr": platform_fee,
            "rider_payout_pkr": rider_payout,
            "per_order_delivery_pkr": per_order_fee,
            "savings_pkr": savings,
            "savings_pct": savings_pct,
            "stops": updated_stops,
            "rider_whatsapp_text": "\n".join(rider_lines),
            "recommended_reason": (
                f"Operator-adjusted plan: {len(updated_stops)} stop(s), {VEHICLE_LABELS[vehicle]} at {time_slot} (~{est_mins} min)."
            ),
        }
    )
