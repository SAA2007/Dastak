import React, { useEffect, useRef, useState } from "react";
import L from "leaflet";
import { Layers } from "lucide-react";

const BATCH_COLORS = ["#15803d", "#0284c7", "#b45309", "#7c3aed", "#be123c"];

export default function GikiLeafletMap({
  zones,
  vendors,
  proposedBatches,
  dispatchedBatches,
  selectedBatchId,
  pickMode = false,
  pickedCoords = null,
  onPickCoords,
}) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const layerGroupRef = useRef(null);
  const tileLayerRef = useRef(null);
  const hasInitialFitRef = useRef(false);
  const prevSelectedRef = useRef(null);
  const lastAllBoundsRef = useRef(null);
  const [satellite, setSatellite] = useState(true);

  const allBatches = [...proposedBatches, ...dispatchedBatches];

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = L.map(containerRef.current, {
      center: [34.0701, 72.6428],
      zoom: 15,
      minZoom: 10,
      maxZoom: 20,
      zoomControl: true,
    });
    const tiles = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
      attribution: "Imagery &copy; Esri",
      maxNativeZoom: 18,
      maxZoom: 20,
    }).addTo(map);
    const layerGroup = L.layerGroup().addTo(map);

    const markUserView = () => {
      hasInitialFitRef.current = true;
    };
    map.on("zoomstart dragstart", markUserView);

    mapRef.current = map;
    tileLayerRef.current = tiles;
    layerGroupRef.current = layerGroup;

    return () => {
      map.off("zoomstart dragstart", markUserView);
      map.remove();
      mapRef.current = null;
      tileLayerRef.current = null;
      layerGroupRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const handler = (e) => {
      if (pickMode && onPickCoords) {
        onPickCoords(Number(e.latlng.lat.toFixed(6)), Number(e.latlng.lng.toFixed(6)));
      }
    };
    map.on("click", handler);
    map.getContainer().style.cursor = pickMode ? "crosshair" : "";
    return () => {
      map.off("click", handler);
    };
  }, [pickMode, onPickCoords]);

  useEffect(() => {
    if (!mapRef.current || !tileLayerRef.current) return;
    mapRef.current.removeLayer(tileLayerRef.current);
    const url = satellite
      ? "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
      : "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";
    const attr = satellite ? "Imagery &copy; Esri" : "&copy; OpenStreetMap contributors";
    tileLayerRef.current = L.tileLayer(url, {
      attribution: attr,
      maxNativeZoom: satellite ? 18 : 19,
      maxZoom: 20,
    }).addTo(mapRef.current);
  }, [satellite]);

  useEffect(() => {
    const map = mapRef.current;
    const lg = layerGroupRef.current;
    if (!map || !lg) return;

    lg.clearLayers();
    const zoneMap = Object.fromEntries(zones.map((z) => [z.zone_id, z]));
    const vendorMap = Object.fromEntries(vendors.map((v) => [v.vendor_id, v]));

    let focusBounds = null;
    const allRouteBounds = L.latLngBounds([]);

    // Draw zone markers first so numbered batch stop markers render cleanly on top
    zones.forEach((z) => {
      const isShop = z.zone_type === "VENDOR_HUB";
      const isOutside = z.region_group === "OUTSIDE_GIKI";
      const fillColor = isShop ? "#d97706" : isOutside ? "#7c3aed" : "#15803d";
      const marker = L.circleMarker([z.lat, z.lng], {
        radius: isShop ? 7.5 : 6,
        color: "#ffffff",
        weight: 2,
        fillColor,
        fillOpacity: 0.92,
      }).addTo(lg);
      if (z.zone_id !== "SWABI_HUB" && z.zone_id !== "GHAZI_TARBELA") {
        allRouteBounds.extend([z.lat, z.lng]);
      }

      const badge = isShop ? "Vendor Pickup Hub" : isOutside ? "Outside-GIKI Destination" : "GIKI Destination";
      marker.bindTooltip(`${isShop ? "[Hub] " : ""}${z.name}`, {
        permanent: false,
        direction: "top",
        offset: [0, -6],
      });
      marker.bindPopup(
        `<div style="font-size:12px;"><strong>${z.name}</strong><br/><span style="opacity:0.78">${badge}</span><br/>${z.notes}<br/>Solo fee: Rs. ${z.solo_delivery_pkr}</div>`
      );
    });

    allBatches.forEach((batch, idx) => {
      const color = BATCH_COLORS[idx % BATCH_COLORS.length];
      const isSelected = selectedBatchId === batch.batch_id;
      const dimmed = Boolean(selectedBatchId && !isSelected);
      let coords = batch.route_coords;
      if (!coords || coords.length < 2) {
        const vendor = vendorMap[batch.vendor_id];
        const hub = zoneMap[vendor?.zone_id || "TUC_SHOP"];
        coords = [];
        if (hub) coords.push([hub.lat, hub.lng]);
        batch.stops.forEach((s) => coords.push([s.lat, s.lng]));
      }
      if (coords.length >= 2) {
        const line = L.polyline(coords, {
          color,
          weight: isSelected ? 5.5 : 3.75,
          opacity: dimmed ? 0.22 : 0.92,
          dashArray: batch.status === "DISPATCHED" || batch.status === "COMPLETED" ? undefined : "7 6",
        }).addTo(lg);
        line.bindPopup(
          `<div style="font-size:12px;"><strong>${batch.batch_id}</strong> (${batch.vendor_name})<br/>${batch.vehicle_label}<br/>Road Distance: <b>${batch.total_distance_km} km</b> (~${batch.est_travel_mins} min)</div>`
        );
        allRouteBounds.extend(line.getBounds());
        if (isSelected) {
          focusBounds = line.getBounds();
        }
      }

      // Draw numbered stop pins along the batch
      batch.stops.forEach((stop) => {
        const icon = L.divIcon({
          className: "",
          html: `<div style="background:${color};color:#fff;border:2px solid #fff;border-radius:999px;width:22px;height:22px;display:flex;align-items:center;justify-content:center;font-size:10px;font-weight:700;box-shadow:0 2px 5px rgba(0,0,0,.4);">${stop.stop_number}</div>`,
          iconSize: [22, 22],
          iconAnchor: [11, 11],
        });
        L.marker([stop.lat, stop.lng], { icon, zIndexOffset: 500 })
          .addTo(lg)
          .bindTooltip(`${batch.batch_id} Stop #${stop.stop_number}: ${stop.room_or_landmark || stop.drop_zone_name}`);
      });
    });

    if (pickedCoords) {
      L.circleMarker([pickedCoords.lat, pickedCoords.lng], {
        radius: 8,
        color: "#7c3aed",
        weight: 3,
        fillColor: "#c4b5fd",
        fillOpacity: 0.9,
      })
        .addTo(lg)
        .bindTooltip("New Zone Pin");
    }

    lastAllBoundsRef.current = allRouteBounds;
    const selectionChanged = selectedBatchId !== prevSelectedRef.current;
    prevSelectedRef.current = selectedBatchId;

    if (!hasInitialFitRef.current && allRouteBounds.isValid()) {
      map.fitBounds(allRouteBounds.pad(0.14));
      hasInitialFitRef.current = true;
    } else if (selectionChanged) {
      if (focusBounds && focusBounds.isValid()) {
        map.fitBounds(focusBounds.pad(0.22));
      } else if (allRouteBounds.isValid()) {
        map.fitBounds(allRouteBounds.pad(0.14));
      }
    }
  }, [zones, vendors, proposedBatches, dispatchedBatches, selectedBatchId, pickedCoords]);

  return (
    <div className="overflow-hidden rounded-xl border border-stone-200 bg-white shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-stone-200 px-4 py-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">
            GIKI Campus &amp; Outside-GIKI Road Routing Map (OpenStreetMap + OSRM)
          </h3>
          <p className="text-xs text-slate-500">
            {pickMode
              ? "Click anywhere on the map to set the new expandable zone coordinates."
              : "All proposed & dispatched routes shown with stop numbers · Click a batch card to zoom."}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <span className="flex items-center gap-1.5 text-slate-700">
            <span className="h-2.5 w-2.5 rounded-full bg-emerald-700" /> Destination
          </span>
          <span className="flex items-center gap-1.5 text-slate-700">
            <span className="h-2.5 w-2.5 rounded-full bg-amber-600" /> Vendor Hub
          </span>
          <span className="flex items-center gap-1.5 text-slate-700">
            <span className="h-2.5 w-2.5 rounded-full bg-violet-700" /> Expanded
          </span>
          <button
            type="button"
            onClick={() => {
              if (mapRef.current && lastAllBoundsRef.current && lastAllBoundsRef.current.isValid()) {
                mapRef.current.fitBounds(lastAllBoundsRef.current.pad(0.14));
              }
            }}
            className="rounded-lg border border-stone-300 bg-stone-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-stone-100"
          >
            Reset Zoom
          </button>
          <button
            type="button"
            onClick={() => setSatellite((s) => !s)}
            className="inline-flex items-center gap-1 rounded-lg border border-stone-300 bg-stone-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-stone-100"
          >
            <Layers className="h-3.5 w-3.5" />
            {satellite ? "Street View" : "Satellite"}
          </button>
        </div>
      </div>

      {/* Route Legend */}
      {allBatches.length > 0 && (
        <div className="flex flex-wrap gap-2 border-b border-stone-200 bg-stone-50 px-4 py-2 text-[11px]">
          {allBatches.map((b, idx) => (
            <span
              key={b.batch_id}
              className="inline-flex items-center gap-1.5 rounded-full border border-stone-200 bg-white px-2.5 py-0.5 text-slate-800"
            >
              <span
                className="h-2.5 w-2.5 rounded-full"
                style={{ backgroundColor: BATCH_COLORS[idx % BATCH_COLORS.length] }}
              />
              <strong>{b.batch_id}</strong>: {b.vendor_name} ({b.stops.length} stops · {b.total_distance_km} km)
            </span>
          ))}
        </div>
      )}

      <div ref={containerRef} className="h-96 w-full bg-stone-100" />
    </div>
  );
}
