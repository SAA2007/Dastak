import React, { useState } from "react";
import { ChevronDown, ChevronUp, Crosshair, ExternalLink, MapPin, Navigation, PlusCircle, Send, SlidersHorizontal, Sparkles, Truck } from "lucide-react";
import GikiLeafletMap from "./GikiLeafletMap.jsx";
import { getRolling24hSlots } from "../utils/slots.js";

const VEHICLES = [
  { value: "ON_FOOT", label: "On-Foot Runner (<=4 kg)" },
  { value: "E_BIKE", label: "Campus E-Bike (<=15 kg)" },
  { value: "MOTORBIKE", label: "Motorbike Rider (<=35 kg)" },
  { value: "LOADER_VAN", label: "Loader / Suzuki Van (>35 kg)" },
];

const RIDERS = [
  "Rider 1 — Ali (Campus E-Bike)",
  "Rider 2 — Bilal (Topi Motorbike)",
  "Rider 3 — Usman (Loader Van)",
];

const EXPAND_PRESETS = [
  { name: "Topi Chowk", lat: 34.0704, lng: 72.6224, group: "OUTSIDE_GIKI", fee: 240 },
  { name: "Tarbela Ghazi Colony", lat: 34.0221, lng: 72.6485, group: "OUTSIDE_GIKI", fee: 590 },
  { name: "GIKI Transport / Rightbank", lat: 34.0698, lng: 72.6482, group: "INSIDE_GIKI", fee: 60 },
];

function ProposedBatchCard({ batch, viewerRole = "admin", onDispatch, onSelect, selected }) {
  const slotOptions = getRolling24hSlots(batch.time_slot);
  const [vehicle, setVehicle] = useState(batch.vehicle_type);
  const [slot, setSlot] = useState(batch.time_slot);
  const [rider, setRider] = useState(batch.assigned_rider || RIDERS[0]);
  const [riderPhone, setRiderPhone] = useState("");
  const [sendRiderWa, setSendRiderWa] = useState(false);
  const [customOpen, setCustomOpen] = useState(false);
  const [busy, setBusy] = useState(false);

  const isCustomized =
    vehicle !== batch.vehicle_type || slot !== batch.time_slot || rider !== (batch.assigned_rider || RIDERS[0]) || Boolean(riderPhone);

  const handleDispatch = async (e) => {
    e.stopPropagation();
    setBusy(true);
    try {
      await onDispatch(batch.batch_id, {
        vehicle_override: vehicle,
        time_slot_override: slot,
        assigned_rider: rider,
        rider_phone: riderPhone || null,
        send_rider_whatsapp: sendRiderWa && Boolean(riderPhone),
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      onClick={() => onSelect(batch.batch_id)}
      className={`cursor-pointer rounded-xl border bg-white p-4 shadow-sm transition ${
        selected ? "border-emerald-600 ring-2 ring-emerald-500/20" : "border-stone-200 hover:border-stone-300"
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs font-bold text-slate-900">{batch.batch_id}</span>
            <span
              className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${
                batch.vendor_location_type === "OUTSIDE_GIKI"
                  ? "border-amber-200 bg-amber-50 text-amber-800"
                  : "border-emerald-200 bg-emerald-50 text-emerald-800"
              }`}
            >
              {batch.vendor_location_type === "OUTSIDE_GIKI" ? "Outside GIKI (Topi)" : "Inside GIKI"}
            </span>
            <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">
              {batch.order_ids.length} order(s) · {batch.total_weight_kg} kg
            </span>
            <span className="inline-flex items-center gap-1 rounded-full bg-sky-50 px-2 py-0.5 text-[11px] font-medium text-sky-800">
              <Navigation className="h-3 w-3" />
              {batch.total_distance_km} km · ~{batch.est_travel_mins} min
            </span>
          </div>
          <h4 className="mt-1 text-sm font-bold text-slate-900">
            Pickup Shop: {batch.vendor_name.replace(" (Synthetic)", "")}
          </h4>
        </div>

        <div className="text-right">
          {viewerRole === "admin" ? (
            <>
              <div className="text-sm font-bold text-emerald-700">
                Delivery Total: Rs. {batch.batched_cost_pkr}
              </div>
              <div className="text-[11px] text-slate-600">
                Rs. {batch.per_order_delivery_pkr}/order (Standard Rate) · Rider: Rs.{" "}
                {batch.rider_payout_pkr ?? Math.max(0, batch.batched_cost_pkr - (batch.platform_fee_pkr ?? 0))} · Platform Fee: Rs.{" "}
                {batch.platform_fee_pkr ?? 0}
              </div>
            </>
          ) : viewerRole === "lala" ? (
            <>
              <div className="text-sm font-bold text-emerald-700">
                Store Subtotal: Rs. {batch.stops.reduce((acc, s) => acc + (s.subtotal_pkr || 0), 0)}
              </div>
              <div className="text-[11px] text-slate-600">
                {batch.stops.length} order(s) ready for store prep &amp; batching
              </div>
            </>
          ) : (
            <>
              <div className="text-sm font-bold text-sky-700">
                Wave: {batch.time_slot}
              </div>
              <div className="text-[11px] text-slate-600">
                {batch.stops.length} stop(s) · Standard customer rate: Rs. {batch.per_order_delivery_pkr}/order
              </div>
            </>
          )}
        </div>
      </div>

      {/* Stops */}
      <div className="mt-3 space-y-1.5 rounded-lg border border-stone-200 bg-stone-50 p-2.5 text-xs">
        {batch.stops.map((s) => (
          <div key={s.order_id} className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-slate-800">
              <span className="mr-1.5 inline-flex h-4 w-4 items-center justify-center rounded-full bg-emerald-700 text-[10px] font-bold text-white">
                {s.stop_number}
              </span>
              <strong>{s.drop_zone_name}</strong> ({s.room_or_landmark}) — {s.items_summary}
            </span>
            <span className="font-mono text-slate-600">
              {viewerRole === "lala"
                ? `${s.customer_alias} · Food: Rs. ${s.subtotal_pkr}`
                : `${s.customer_alias} · Collect COD: Rs. ${s.subtotal_pkr + s.split_delivery_pkr}`}
            </span>
          </div>
        ))}
      </div>

      {/* Auto-Computed Algorithm Plan */}
      <div
        className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50/70 p-3 text-xs"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 font-bold text-emerald-900">
            <Sparkles className="h-3.5 w-3.5 text-emerald-700" />
            Algorithm Recommended Plan
          </span>
          <button
            type="button"
            onClick={() => setCustomOpen((v) => !v)}
            className="inline-flex items-center gap-1 rounded border border-emerald-300 bg-white px-2 py-0.5 text-[11px] font-semibold text-emerald-800 hover:bg-emerald-50"
          >
            <SlidersHorizontal className="h-3 w-3" />
            Customize Plan
            {customOpen ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
          </button>
        </div>
        <p className="mt-1 text-[11px] text-emerald-900">
          {batch.recommended_reason ||
            `Use ${batch.vehicle_label} at ${batch.time_slot} with ${batch.assigned_rider} (~${batch.est_travel_mins} min road route).`}
        </p>
        <div className="mt-1.5 flex flex-wrap gap-2 text-[11px] font-semibold text-slate-800">
          <span className="rounded bg-white px-2 py-0.5 border border-emerald-200">
            Vehicle: {VEHICLES.find((v) => v.value === vehicle)?.label || vehicle}
          </span>
          <span className="rounded bg-white px-2 py-0.5 border border-emerald-200">Slot: {slot}</span>
          <span className="rounded bg-white px-2 py-0.5 border border-emerald-200">Rider: {rider}</span>
        </div>

        {customOpen && (
          <div className="mt-3 grid gap-2 border-t border-emerald-200 pt-3 sm:grid-cols-2">
            <div>
              <label className="block text-[10px] font-medium text-slate-600">Override Vehicle</label>
              <select
                value={vehicle}
                onChange={(e) => setVehicle(e.target.value)}
                className="mt-0.5 w-full rounded border border-stone-300 bg-white px-2 py-1.5 text-xs text-slate-900"
              >
                {VEHICLES.map((v) => (
                  <option key={v.value} value={v.value}>
                    {v.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[10px] font-medium text-slate-600">Override Delivery Wave (Next 24h)</label>
              <select
                value={slot}
                onChange={(e) => setSlot(e.target.value)}
                className="mt-0.5 w-full rounded border border-stone-300 bg-white px-2 py-1.5 text-xs text-slate-900"
              >
                {slotOptions.map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[10px] font-medium text-slate-600">Override Rider</label>
              <select
                value={rider}
                onChange={(e) => setRider(e.target.value)}
                className="mt-0.5 w-full rounded border border-stone-300 bg-white px-2 py-1.5 text-xs text-slate-900"
              >
                {RIDERS.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[10px] font-medium text-slate-600">Optional Rider WhatsApp</label>
              <input
                type="text"
                placeholder="03XX-XXXXXXX"
                value={riderPhone}
                onChange={(e) => {
                  setRiderPhone(e.target.value);
                  setSendRiderWa(Boolean(e.target.value));
                }}
                className="mt-0.5 w-full rounded border border-stone-300 bg-white px-2 py-1.5 text-xs text-slate-900"
              />
            </div>
          </div>
        )}
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2" onClick={(e) => e.stopPropagation()}>
        <span className="text-[11px] text-slate-500">
          OSRM road route · Uploads dispatch manifest to S3 &amp; Rider Tasks
        </span>
        <button
          type="button"
          disabled={busy}
          onClick={handleDispatch}
          className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
        >
          <Send className="h-3.5 w-3.5" />
          {busy
            ? "Dispatching..."
            : viewerRole === "lala"
            ? "Confirm Store Batching"
            : isCustomized
            ? "Dispatch Custom Plan"
            : "Approve & Dispatch Recommended Plan"}
        </button>
      </div>
    </div>
  );
}

export default function BatchingTab({
  zones,
  vendors,
  proposedBatches,
  dispatchedBatches,
  viewerRole = "admin",
  onDispatch,
  onAddZone,
  canAddZone = true,
}) {
  const [selectedBatchId, setSelectedBatchId] = useState(null);
  const [zoneName, setZoneName] = useState("");
  const [regionGroup, setRegionGroup] = useState("OUTSIDE_GIKI");
  const [soloFee, setSoloFee] = useState(260);
  const [lat, setLat] = useState(34.0704);
  const [lng, setLng] = useState(72.6224);
  const [pickMode, setPickMode] = useState(false);

  const handlePickCoords = (newLat, newLng) => {
    setLat(newLat);
    setLng(newLng);
    setPickMode(false);
  };

  const handleCreateZone = async (e) => {
    e.preventDefault();
    if (!zoneName.trim()) return;
    await onAddZone({
      zone_id: zoneName.trim().toUpperCase().replace(/[^A-Z0-9]+/g, "_").slice(0, 18),
      name: zoneName.trim(),
      cluster: zoneName.trim(),
      region_group: regionGroup,
      zone_type: "DESTINATION",
      lat: Number(lat),
      lng: Number(lng),
      minutes_from_hub: regionGroup === "OUTSIDE_GIKI" ? 20 : 6,
      solo_delivery_pkr: Number(soloFee),
      notes: "Expandable destination added via Operator Console",
    });
    setZoneName("");
    setPickMode(false);
  };

  return (
    <div className="grid gap-6 lg:grid-cols-12">
      <div className="space-y-4 lg:col-span-6">
        <GikiLeafletMap
          zones={zones}
          vendors={vendors}
          proposedBatches={proposedBatches}
          dispatchedBatches={dispatchedBatches}
          selectedBatchId={selectedBatchId}
          pickMode={pickMode}
          pickedCoords={zoneName ? { lat: Number(lat), lng: Number(lng) } : null}
          onPickCoords={handlePickCoords}
        />

        {canAddZone && (
        <form
          onSubmit={handleCreateZone}
          className="rounded-xl border border-stone-200 bg-white p-4 shadow-sm"
        >
          <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
            <span className="flex items-center gap-1.5 text-xs font-bold text-slate-900">
              <MapPin className="h-4 w-4 text-emerald-700" />
              Expandable Scope: Add New Delivery Destination
            </span>
            <button
              type="button"
              onClick={() => setPickMode((p) => !p)}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-semibold ${
                pickMode
                  ? "bg-violet-700 text-white"
                  : "border border-stone-300 bg-stone-50 text-slate-700 hover:bg-stone-100"
              }`}
            >
              <Crosshair className="h-3.5 w-3.5" />
              {pickMode ? "Click Map Now..." : "Pick Pin on Map"}
            </button>
          </div>
          <p className="mb-2 text-[11px] text-slate-500">
            Click a preset or pick coordinates directly on the map to expand delivery beyond GIKI (e.g., Topi Chowk, Tarbela, Swabi).
          </p>

          <div className="mb-2 flex flex-wrap gap-1.5">
            {EXPAND_PRESETS.map((p) => (
              <button
                key={p.name}
                type="button"
                onClick={() => {
                  setZoneName(p.name);
                  setLat(p.lat);
                  setLng(p.lng);
                  setRegionGroup(p.group);
                  setSoloFee(p.fee);
                }}
                className="rounded border border-stone-300 bg-stone-50 px-2 py-0.5 text-[11px] text-slate-700 hover:bg-stone-100"
              >
                + {p.name}
              </button>
            ))}
          </div>

          <div className="grid gap-2 sm:grid-cols-3">
            <input
              type="text"
              placeholder="Destination name"
              value={zoneName}
              onChange={(e) => setZoneName(e.target.value)}
              className="rounded border border-stone-300 bg-white px-2.5 py-1.5 text-xs text-slate-900 sm:col-span-2"
            />
            <select
              value={regionGroup}
              onChange={(e) => setRegionGroup(e.target.value)}
              className="rounded border border-stone-300 bg-white px-2 py-1.5 text-xs text-slate-900"
            >
              <option value="OUTSIDE_GIKI">Outside GIKI</option>
              <option value="INSIDE_GIKI">Inside GIKI</option>
            </select>
          </div>
          <div className="mt-2 grid grid-cols-4 items-center gap-2 text-xs">
            <input
              type="number"
              step="0.0001"
              value={lat}
              onChange={(e) => setLat(e.target.value)}
              placeholder="Lat"
              className="rounded border border-stone-300 bg-white px-2 py-1 text-xs text-slate-900"
            />
            <input
              type="number"
              step="0.0001"
              value={lng}
              onChange={(e) => setLng(e.target.value)}
              placeholder="Lng"
              className="rounded border border-stone-300 bg-white px-2 py-1 text-xs text-slate-900"
            />
            <input
              type="number"
              value={soloFee}
              onChange={(e) => setSoloFee(e.target.value)}
              placeholder="Solo PKR"
              className="rounded border border-stone-300 bg-white px-2 py-1 text-xs text-slate-900"
            />
            <button
              type="submit"
              className="inline-flex items-center justify-center gap-1 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
            >
              <PlusCircle className="h-3.5 w-3.5" /> Add
            </button>
          </div>
        </form>
        )}
      </div>

      <div className="space-y-6 lg:col-span-6">
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-950">
          <strong>Delivery Rates &amp; Dispatch Batching:</strong> Inside GIKI deliveries stay fixed at{" "}
          <strong>Rs. 60 flat</strong>. Outside-GIKI trips (e.g. One Bite near Civil Hospital Topi) are priced by{" "}
          <strong>round-trip distance</strong> from GIKI &amp; back. Same-wave orders batch onto one rider without cutting customer fees — eliminating duplicate trips with a small platform fee.
        </div>

        <div>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-base font-bold text-slate-900">
              <Truck className="h-4 w-4 text-emerald-700" />
              Auto-Computed Dispatch Plans ({proposedBatches.length})
            </h2>
            <span className="text-xs text-slate-500">Click any plan to highlight its road route</span>
          </div>

          {proposedBatches.length === 0 ? (
            <div className="rounded-xl border border-dashed border-stone-300 bg-white p-6 text-center text-xs text-slate-500">
              No approved orders waiting to be batched. Approve an order in Order Approvals first.
            </div>
          ) : (
            <div className="space-y-4">
              {proposedBatches.map((batch) => (
                <ProposedBatchCard
                  key={batch.batch_id}
                  batch={batch}
                  viewerRole={viewerRole}
                  selected={selectedBatchId === batch.batch_id}
                  onSelect={(id) => setSelectedBatchId(selectedBatchId === id ? null : id)}
                  onDispatch={onDispatch}
                />
              ))}
            </div>
          )}
        </div>

        <div>
          <h3 className="mb-2 text-sm font-bold text-slate-900">
            Dispatched Manifests in Amazon S3 ({dispatchedBatches.length})
          </h3>
          {dispatchedBatches.length === 0 ? (
            <p className="text-xs text-slate-500">
              Dispatched batches appear here with S3 links and move to the Riders &amp; Tasks tab.
            </p>
          ) : (
            <div className="space-y-3">
              {dispatchedBatches.map((b) => (
                <div key={b.batch_id} className="rounded-xl border border-stone-200 bg-white p-3 text-xs shadow-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="font-mono font-bold text-slate-900">{b.batch_id}</span> ·{" "}
                      <strong className="text-slate-900">{b.vendor_name.replace(" (Synthetic)", "")}</strong> ·{" "}
                      {b.time_slot} ·{" "}
                      <span className="font-semibold text-emerald-700">{b.status}</span>
                    </div>
                    {b.s3_manifest_url && (
                      <a
                        href={b.s3_manifest_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 rounded-lg border border-sky-300 bg-sky-50 px-2.5 py-1 font-semibold text-sky-800 hover:bg-sky-100"
                      >
                        <ExternalLink className="h-3.5 w-3.5" />
                        Open S3 Manifest
                      </a>
                    )}
                  </div>
                  <div className="mt-1.5 text-slate-600">
                    {viewerRole === "admin" ? (
                      <>
                        {b.assigned_rider} · Delivery: <strong className="text-emerald-700">Rs. {b.batched_cost_pkr}</strong> ·
                        Platform Fee: Rs. {b.platform_fee_pkr ?? 0} · {b.total_distance_km} km (~{b.est_travel_mins} min)
                      </>
                    ) : viewerRole === "lala" ? (
                      <>
                        {b.assigned_rider} · Store Food Total:{" "}
                        <strong className="text-emerald-700">
                          Rs. {(b.stops || []).reduce((acc, s) => acc + (s.subtotal_pkr || 0), 0)}
                        </strong>{" "}
                        · {b.stops?.length || b.order_ids?.length || 1} stop(s)
                      </>
                    ) : (
                      <>
                        {b.assigned_rider} · {b.stops?.length || b.order_ids?.length || 1} stop(s) · {b.total_distance_km} km (~
                        {b.est_travel_mins} min)
                      </>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
