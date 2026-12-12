import React, { useState } from "react";
import { Bike, CheckCircle2, MapPin, MessageCircle, Navigation } from "lucide-react";

const RIDERS = [
  "ALL",
  "Rider 1 — Ali (Campus E-Bike)",
  "Rider 2 — Bilal (Topi Motorbike)",
  "Rider 3 — Usman (Loader Van)",
];

export default function RidersTab({ batches, onMarkStopDelivered, onPingCustomer }) {
  const [selectedRider, setSelectedRider] = useState("ALL");
  const [busyStop, setBusyStop] = useState(null);

  const visible = selectedRider === "ALL" ? batches : batches.filter((b) => b.assigned_rider === selectedRider);
  const activeBatches = visible.filter((b) => b.status !== "COMPLETED");
  const completedBatches = visible.filter((b) => b.status === "COMPLETED");

  const handleDeliver = async (batchId, orderId) => {
    setBusyStop(orderId);
    try {
      await onMarkStopDelivered(batchId, orderId);
    } finally {
      setBusyStop(null);
    }
  };

  const renderBatchCard = (batch) => {
    const doneCount = batch.stops.filter((s) => s.delivered).length;
    return (
      <div key={batch.batch_id} className="rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-2 border-b border-stone-100 pb-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-xs font-bold text-slate-900">{batch.batch_id}</span>
              <span
                className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                  batch.status === "COMPLETED"
                    ? "bg-emerald-100 text-emerald-800"
                    : "bg-sky-100 text-sky-800"
                }`}
              >
                {batch.status} ({doneCount}/{batch.stops.length} stops)
              </span>
            </div>
            <div className="mt-1 text-sm font-bold text-slate-900">{batch.assigned_rider}</div>
            <div className="text-xs text-slate-500">
              Pickup: <strong>{batch.vendor_name.replace(" (Synthetic)", "")}</strong> · {batch.time_slot}
            </div>
          </div>
          <div className="text-right text-xs">
            <span className="inline-flex items-center gap-1 rounded-full bg-stone-100 px-2.5 py-1 font-medium text-slate-700">
              <Navigation className="h-3 w-3 text-emerald-700" />
              {batch.total_distance_km} km · ~{batch.est_travel_mins} min
            </span>
          </div>
        </div>

        <div className="mt-3 space-y-2.5">
          {batch.stops.map((s) => (
            <div
              key={s.order_id}
              className={`rounded-lg border p-3 text-xs ${
                s.delivered ? "border-emerald-200 bg-emerald-50/50" : "border-stone-200 bg-stone-50"
              }`}
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                    <MapPin className="h-3.5 w-3.5 text-emerald-700" />
                    Stop {s.stop_number}: {s.drop_zone_name} ({s.room_or_landmark})
                  </div>
                  <div className="mt-0.5 text-slate-700">{s.items_summary}</div>
                  <div className="mt-0.5 font-mono text-[11px] text-slate-500">
                    {s.customer_alias} · {s.customer_phone_masked} · Collect COD:{" "}
                    <strong className="text-slate-900">Rs. {s.subtotal_pkr + s.split_delivery_pkr}</strong>
                  </div>
                </div>

                <div className="flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    onClick={() =>
                      onPingCustomer(
                        s.customer_key,
                        `Assalam o alaikum! Aapka rider (${batch.assigned_rider.split(" (")[0]}) ${s.drop_zone_name} par pahunch gaya hai. Total COD: Rs. ${s.subtotal_pkr + s.split_delivery_pkr}.`
                      )
                    }
                    className="inline-flex items-center gap-1 rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-[11px] font-medium text-slate-700 hover:bg-stone-100"
                  >
                    <MessageCircle className="h-3.5 w-3.5 text-emerald-700" />
                    Ping Arrival
                  </button>

                  {s.delivered ? (
                    <span className="inline-flex items-center gap-1 rounded-lg bg-emerald-100 px-2.5 py-1.5 text-[11px] font-semibold text-emerald-800">
                      <CheckCircle2 className="h-3.5 w-3.5" /> Delivered
                    </span>
                  ) : (
                    <button
                      type="button"
                      disabled={busyStop === s.order_id}
                      onClick={() => handleDeliver(batch.batch_id, s.order_id)}
                      className="inline-flex items-center gap-1 rounded-lg bg-emerald-700 px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      {busyStop === s.order_id ? "..." : "Mark Delivered"}
                    </button>
                  )}
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
        <div>
          <h2 className="flex items-center gap-2 text-base font-bold text-slate-900">
            <Bike className="h-4 w-4 text-emerald-700" />
            Rider Console &amp; Active Tasks ({activeBatches.length})
          </h2>
          <p className="text-xs text-slate-500">
            Active deliveries appear below. Once all stops are marked delivered, active tasks drop to 0 and completed runs move to delivery history.
          </p>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {RIDERS.map((r) => (
            <button
              key={r}
              type="button"
              onClick={() => setSelectedRider(r)}
              className={`rounded-lg px-2.5 py-1.5 text-xs font-medium ${
                selectedRider === r
                  ? "bg-emerald-700 text-white"
                  : "border border-stone-300 bg-stone-50 text-slate-700 hover:bg-stone-100"
              }`}
            >
              {r === "ALL" ? "All Riders" : r.split(" (")[0]}
            </button>
          ))}
        </div>
      </div>

      {activeBatches.length === 0 ? (
        <div className="rounded-xl border border-dashed border-stone-300 bg-white p-8 text-center text-sm text-slate-500">
          {completedBatches.length > 0
            ? "All dispatched deliveries are completed — 0 active tasks right now."
            : (
              <>
                No active rider tasks yet. Go to <strong>Delivery Batching &amp; Map</strong> and click{" "}
                <strong>Approve &amp; Dispatch Recommended Plan</strong> to assign a task.
              </>
            )}
        </div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {activeBatches.map(renderBatchCard)}
        </div>
      )}

      {completedBatches.length > 0 && (
        <div className="space-y-3 pt-2">
          <h3 className="text-xs font-bold uppercase tracking-wide text-slate-500">
            Completed Delivery Runs ({completedBatches.length})
          </h3>
          <div className="grid gap-4 opacity-90 lg:grid-cols-2">
            {completedBatches.map(renderBatchCard)}
          </div>
        </div>
      )}
    </div>
  );
}
