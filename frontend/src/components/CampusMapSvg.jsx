import React from "react";

const BATCH_COLORS = ["#f59e0b", "#10b981", "#38bdf8", "#a855f7", "#fb7185"];

export default function CampusMapSvg({ zones, vendors, proposedBatches, dispatchedBatches, selectedBatchId }) {
  const zoneMap = Object.fromEntries(zones.map((z) => [z.zone_id, z]));
  const vendorMap = Object.fromEntries(vendors.map((v) => [v.vendor_id, v]));
  const allBatches = [...proposedBatches, ...dispatchedBatches.slice(0, 3)];

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/80 p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-white">GIKI Campus + Topi Expandable Zone Network</h3>
          <p className="text-xs text-slate-400">
            Visualizing hub-to-drop routes for batched deliveries (Synthetic demo coordinates)
          </p>
        </div>
        <div className="flex items-center gap-3 text-[11px] text-slate-300">
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" /> Inside GIKI
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-amber-400" /> Outside GIKI (Topi)
          </span>
        </div>
      </div>

      <svg viewBox="0 0 100 100" className="h-80 w-full rounded-lg border border-slate-800 bg-slate-950">
        {/* Campus boundary ring */}
        <ellipse
          cx="48"
          cy="50"
          rx="40"
          ry="36"
          fill="rgba(16, 185, 129, 0.04)"
          stroke="rgba(16, 185, 129, 0.25)"
          strokeDasharray="1.5 1.5"
          strokeWidth="0.4"
        />
        <text x="12" y="18" fill="rgba(16, 185, 129, 0.6)" fontSize="2.7" fontWeight="600">
          GIKI CAMPUS BOUNDARY
        </text>

        {/* Main road to Topi */}
        <line
          x1="48"
          y1="48"
          x2="94"
          y2="88"
          stroke="rgba(148, 163, 184, 0.2)"
          strokeWidth="0.7"
          strokeDasharray="1.2 1"
        />

        {/* Batch route paths */}
        {allBatches.map((batch, idx) => {
          const color = BATCH_COLORS[idx % BATCH_COLORS.length];
          const vendor = vendorMap[batch.vendor_id];
          const hub = zoneMap[vendor?.zone_id || "TUCK_HUB"] || { x: 48, y: 48 };
          const points = [[hub.x, hub.y], ...batch.stops.map((s) => [s.x, s.y])];
          const polyline = points.map((p) => p.join(",")).join(" ");
          const isHighlighted = !selectedBatchId || selectedBatchId === batch.batch_id;
          return (
            <polyline
              key={batch.batch_id}
              points={polyline}
              fill="none"
              stroke={color}
              strokeWidth={isHighlighted ? "1.1" : "0.45"}
              strokeOpacity={isHighlighted ? 0.9 : 0.25}
              strokeDasharray={batch.status === "DISPATCHED" ? undefined : "1.8 1"}
            />
          );
        })}

        {/* Zones */}
        {zones.map((z) => {
          const isOutside = z.region_group === "OUTSIDE_GIKI";
          const isHub = z.zone_id === "TUCK_HUB" || z.zone_id === "TOPI_BAZAAR";
          const fill = isOutside ? "#f59e0b" : "#10b981";
          const labelX = z.x > 75 ? z.x - 2 : z.x + 2.4;
          const anchor = z.x > 75 ? "end" : "start";
          return (
            <g key={z.zone_id}>
              <circle
                cx={z.x}
                cy={z.y}
                r={isHub ? 2.4 : 1.7}
                fill={fill}
                stroke="#020617"
                strokeWidth="0.5"
              />
              <text
                x={labelX}
                y={z.y + 0.8}
                fill="#e2e8f0"
                fontSize="2.5"
                textAnchor={anchor}
                fontWeight={isHub ? "700" : "500"}
              >
                {z.name.replace(" (Outside GIKI)", "").replace(" (Senior Block)", "").replace(" (Boys Wing)", "")}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
