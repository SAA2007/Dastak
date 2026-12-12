import React, { useState } from "react";
import { BookOpen, Database, Plus, Search, Store, Trash2 } from "lucide-react";

function InventoryRow({ item, onRestock, onDeleteItem }) {
  const [deltaAmt, setDeltaAmt] = useState("10");
  const [exactAmt, setExactAmt] = useState(String(item.stock_available));
  const [priceVal, setPriceVal] = useState(String(item.price_pkr));

  return (
    <tr className="hover:bg-stone-50">
      <td className="px-3 py-2">
        <div className="font-semibold text-slate-900">
          {item.name} {item.fragile && <span className="ml-1 text-[10px] font-medium text-amber-700">[Fragile]</span>}
        </div>
        <div className="text-[11px] text-slate-500">{item.aliases.join(", ")}</div>
      </td>
      <td className="px-3 py-2 text-slate-600">{item.vendor_name}</td>
      <td className="px-3 py-2">
        <div className="flex items-center gap-1">
          <span className="text-[11px] text-slate-500">Rs.</span>
          <input
            type="number"
            min="0"
            value={priceVal}
            onChange={(e) => setPriceVal(e.target.value)}
            className="w-16 rounded border border-stone-300 bg-white px-1.5 py-0.5 font-mono text-xs text-slate-900"
          />
          {Number(priceVal) !== item.price_pkr && (
            <button
              type="button"
              onClick={() => onRestock(item.item_id, { price_pkr: Number(priceVal) })}
              className="rounded bg-sky-700 px-1.5 py-0.5 text-[10px] font-semibold text-white hover:bg-sky-800"
            >
              Save
            </button>
          )}
        </div>
      </td>
      <td className="px-3 py-2 font-mono">{item.weight_kg} kg</td>
      <td className="px-3 py-2 font-mono font-bold text-emerald-700">{item.stock_available}</td>
      <td className="px-3 py-2 font-mono font-bold text-amber-700">{item.stock_reserved}</td>
      <td className="px-3 py-2 font-mono font-bold text-sky-700">{item.stock_confirmed}</td>
      <td className="px-3 py-2">
        <div className="flex flex-wrap items-center gap-1">
          <input
            type="number"
            value={deltaAmt}
            onChange={(e) => setDeltaAmt(e.target.value)}
            title="Custom +/- stock amount"
            className="w-14 rounded border border-stone-300 bg-white px-1.5 py-0.5 font-mono text-[11px] text-slate-900"
          />
          <button
            type="button"
            onClick={() => {
              const d = parseInt(deltaAmt, 10);
              if (!Number.isNaN(d) && d !== 0) onRestock(item.item_id, { delta_available: d });
            }}
            className="rounded border border-emerald-300 bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-800 hover:bg-emerald-100"
          >
            +Add
          </button>
          <button
            type="button"
            onClick={() => {
              const d = Math.abs(parseInt(deltaAmt, 10) || 1);
              onRestock(item.item_id, { delta_available: -Math.min(d, item.stock_available) });
            }}
            disabled={item.stock_available <= 0}
            className="rounded border border-amber-300 bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-800 hover:bg-amber-100 disabled:opacity-40"
          >
            -Sub
          </button>
          <input
            type="number"
            min="0"
            value={exactAmt}
            onChange={(e) => setExactAmt(e.target.value)}
            title="Set exact stock count"
            className="w-12 rounded border border-stone-300 bg-white px-1.5 py-0.5 font-mono text-[11px] text-slate-900"
          />
          <button
            type="button"
            onClick={() => {
              const s = parseInt(exactAmt, 10);
              if (!Number.isNaN(s) && s >= 0) onRestock(item.item_id, { set_available: s });
            }}
            className="rounded border border-stone-300 bg-white px-1.5 py-0.5 text-[11px] font-medium text-slate-700 hover:bg-stone-100"
          >
            Set
          </button>
          {onDeleteItem && (
            <button
              type="button"
              onClick={() => onDeleteItem(item.item_id)}
              title="Delete item"
              className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </td>
    </tr>
  );
}

export default function InventoryRagTab({
  items,
  vendors,
  zones = [],
  policies,
  activeOperator = null,
  onRestock,
  onAddItem,
  onDeleteItem,
  onAddVendor,
  onAddPolicy,
  onDeletePolicy,
  onTestRag,
}) {
  const opRole = (activeOperator?.role || "").toLowerCase();
  const isLala = opRole === "lala";
  const isOperator = opRole === "operator";
  const canEditInventory = !isOperator;
  const lalaVendorId = isLala ? activeOperator?.assigned_vendor_id : null;
  const visibleVendors = isLala ? vendors.filter((v) => v.vendor_id === lalaVendorId) : vendors;
  const hubZones = zones.filter((z) => z.zone_type === "VENDOR_HUB" || z.zone_type === "DESTINATION");

  const [searchText, setSearchText] = useState("");
  const [vendorFilter, setVendorFilter] = useState("ALL");
  const [newItem, setNewItem] = useState({
    vendor_id: visibleVendors[0]?.vendor_id || vendors[0]?.vendor_id || "v_ayan",
    name: "",
    aliases: "",
    price_pkr: 300,
    weight_kg: 0.5,
    stock_available: 10,
    fragile: false,
  });

  const [newVendor, setNewVendor] = useState({
    name: "",
    location_type: "INSIDE_GIKI",
    zone_id: "TUC_SHOP",
    category: "Food & Drinks",
    service_type: "Food & Drinks",
    solo_fee_pkr: 60,
  });

  const [newPolicy, setNewPolicy] = useState({
    vendor_id: "ALL",
    visibility: "PUBLIC",
    title: "",
    content: "",
    tags: "",
  });

  const [ragQuery, setRagQuery] = useState("Topi se delivery fee kitni hai aur batch kaise hota hai?");
  const [ragHits, setRagHits] = useState([]);
  const [testingRag, setTestingRag] = useState(false);

  const handleItemSubmit = async (e) => {
    e.preventDefault();
    if (!newItem.name.trim()) return;
    await onAddItem({
      vendor_id: isLala && lalaVendorId ? lalaVendorId : newItem.vendor_id,
      name: newItem.name.trim(),
      aliases: newItem.aliases
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
      price_pkr: Number(newItem.price_pkr),
      weight_kg: Number(newItem.weight_kg),
      stock_available: Number(newItem.stock_available),
      fragile: Boolean(newItem.fragile),
    });
    setNewItem({ ...newItem, name: "", aliases: "" });
  };

  const handleVendorSubmit = async (e) => {
    e.preventDefault();
    if (!onAddVendor || !newVendor.name.trim()) return;
    await onAddVendor({
      name: newVendor.name.trim(),
      location_type: newVendor.location_type,
      zone_id: newVendor.zone_id,
      category: newVendor.category.trim() || "General",
      service_type: newVendor.service_type,
      solo_fee_pkr: newVendor.location_type === "INSIDE_GIKI" ? 60 : Number(newVendor.solo_fee_pkr || 240),
    });
    setNewVendor({ ...newVendor, name: "" });
  };

  const handlePolicySubmit = async (e) => {
    e.preventDefault();
    if (!newPolicy.title.trim() || !newPolicy.content.trim()) return;
    await onAddPolicy({
      vendor_id: newPolicy.vendor_id,
      visibility: newPolicy.visibility,
      title: newPolicy.title.trim(),
      content: newPolicy.content.trim(),
      tags: newPolicy.tags
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean),
    });
    setNewPolicy({ vendor_id: "ALL", visibility: "PUBLIC", title: "", content: "", tags: "" });
  };

  const handleRunRag = async (e) => {
    e.preventDefault();
    if (!ragQuery.trim()) return;
    setTestingRag(true);
    try {
      const res = await onTestRag(ragQuery);
      setRagHits(res.hits || []);
    } finally {
      setTestingRag(false);
    }
  };

  const activeVendorFilter = isLala && lalaVendorId ? lalaVendorId : vendorFilter;
  const filteredItems = items.filter((item) => {
    if (activeVendorFilter !== "ALL" && item.vendor_id !== activeVendorFilter) return false;
    if (!searchText.trim()) return true;
    const q = searchText.trim().toLowerCase();
    return (
      item.name.toLowerCase().includes(q) ||
      item.vendor_name.toLowerCase().includes(q) ||
      item.aliases.some((a) => a.toLowerCase().includes(q))
    );
  });

  return (
    <div className="space-y-6">
      {canEditInventory ? (
      <div>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-base font-bold text-slate-900">
            <Database className="h-4 w-4 text-emerald-700" />
            {isLala
              ? `${activeOperator?.assigned_vendor_name || "My Store"} Inventory (${filteredItems.length})`
              : `Live DynamoDB Inventory & Temporary Holds (${filteredItems.length} / ${items.length})`}
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            {isLala ? (
              <span className="rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1 text-xs font-semibold text-amber-800">
                Lala Store Scope: {activeOperator?.assigned_vendor_name}
              </span>
            ) : (
              <select
                value={vendorFilter}
                onChange={(e) => setVendorFilter(e.target.value)}
                className="rounded-lg border border-stone-300 bg-white px-2.5 py-1 text-xs text-slate-800"
              >
                <option value="ALL">All Stores ({vendors.length})</option>
                {vendors.map((v) => (
                  <option key={v.vendor_id} value={v.vendor_id}>
                    {v.name}
                  </option>
                ))}
              </select>
            )}
            <div className="relative">
              <Search className="pointer-events-none absolute left-2 top-1.5 h-3.5 w-3.5 text-slate-400" />
              <input
                type="text"
                placeholder="Filter item or alias..."
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
                className="rounded-lg border border-stone-300 bg-white py-1 pl-7 pr-2.5 text-xs text-slate-900"
              />
            </div>
          </div>
        </div>

        <div className="max-h-[480px] overflow-auto rounded-xl border border-stone-200 bg-white shadow-sm">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 z-10 border-b border-stone-200 bg-stone-50 text-slate-600">
              <tr>
                <th className="px-3 py-2.5">Item &amp; Aliases</th>
                <th className="px-3 py-2.5">Vendor</th>
                <th className="px-3 py-2.5">Price</th>
                <th className="px-3 py-2.5">Weight</th>
                <th className="px-3 py-2.5 text-emerald-800">Avail</th>
                <th className="px-3 py-2.5 text-amber-800">Hold</th>
                <th className="px-3 py-2.5 text-sky-800">Conf</th>
                <th className="px-3 py-2.5">Custom Stock Adjust &amp; Set</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-100 text-slate-800">
              {filteredItems.map((item) => (
                <InventoryRow
                  key={`${item.item_id}-${item.stock_available}-${item.price_pkr}`}
                  item={item}
                  onRestock={onRestock}
                  onDeleteItem={onDeleteItem}
                />
              ))}
            </tbody>
          </table>
        </div>

        <form
          onSubmit={handleItemSubmit}
          className="mt-3 grid gap-2 rounded-xl border border-stone-200 bg-white p-3 shadow-sm sm:grid-cols-7"
        >
          <select
            disabled={isLala}
            value={isLala && lalaVendorId ? lalaVendorId : newItem.vendor_id}
            onChange={(e) => setNewItem({ ...newItem, vendor_id: e.target.value })}
            className="rounded border border-stone-300 bg-white px-2 py-1.5 text-xs text-slate-900 disabled:bg-stone-100 sm:col-span-2"
          >
            {visibleVendors.map((v) => (
              <option key={v.vendor_id} value={v.vendor_id}>
                {v.name}
              </option>
            ))}
          </select>
          <input
            type="text"
            placeholder="New item name"
            value={newItem.name}
            onChange={(e) => setNewItem({ ...newItem, name: e.target.value })}
            className="rounded border border-stone-300 bg-white px-2 py-1.5 text-xs text-slate-900"
          />
          <input
            type="text"
            placeholder="Aliases (comma)"
            value={newItem.aliases}
            onChange={(e) => setNewItem({ ...newItem, aliases: e.target.value })}
            className="rounded border border-stone-300 bg-white px-2 py-1.5 text-xs text-slate-900"
          />
          <input
            type="number"
            placeholder="PKR"
            value={newItem.price_pkr}
            onChange={(e) => setNewItem({ ...newItem, price_pkr: e.target.value })}
            className="rounded border border-stone-300 bg-white px-2 py-1.5 text-xs text-slate-900"
          />
          <input
            type="number"
            placeholder="Stock"
            value={newItem.stock_available}
            onChange={(e) => setNewItem({ ...newItem, stock_available: e.target.value })}
            className="rounded border border-stone-300 bg-white px-2 py-1.5 text-xs text-slate-900"
          />
          <button
            type="submit"
            className="inline-flex items-center justify-center gap-1 rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800"
          >
            <Plus className="h-3.5 w-3.5" /> Add Item
          </button>
        </form>
      </div>
      ) : (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-base font-bold text-slate-900">
              <Store className="h-4 w-4 text-emerald-700" />
              Partner Stores &amp; Pickup Hubs ({vendors.length})
            </h2>
            <span className="text-xs text-slate-500">
              Vendor item stock &amp; prices are managed by each store&apos;s Lala or Admin. Operators onboard new stores &amp; shop rules below.
            </span>
          </div>
          <div className="max-h-72 overflow-auto rounded-xl border border-stone-200 bg-white shadow-sm">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 border-b border-stone-200 bg-stone-50 text-slate-600">
                <tr>
                  <th className="px-3 py-2">Store Name</th>
                  <th className="px-3 py-2">Location Scope</th>
                  <th className="px-3 py-2">Category</th>
                  <th className="px-3 py-2">Hours / Cutoffs</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100 text-slate-800">
                {vendors.map((v) => (
                  <tr key={v.vendor_id} className="hover:bg-stone-50">
                    <td className="px-3 py-2 font-semibold text-slate-900">{v.name}</td>
                    <td className="px-3 py-2 text-slate-600">{v.location_type === "OUTSIDE_GIKI" ? "Outside GIKI" : "Inside GIKI"}</td>
                    <td className="px-3 py-2 text-slate-600">{v.category}</td>
                    <td className="px-3 py-2 text-[11px] text-slate-500">{v.cutoff_note}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

        {!isLala && onAddVendor && (
          <form
            onSubmit={handleVendorSubmit}
            className="grid gap-2 rounded-xl border border-stone-200 bg-white p-3 shadow-sm sm:grid-cols-7"
          >
            <div className="flex items-center gap-1.5 text-xs font-bold text-slate-900 sm:col-span-7">
              <Store className="h-4 w-4 text-sky-600" />
              Add New Store / Vendor (Operator &amp; Admin)
            </div>
            <input
              type="text"
              placeholder="Store name (e.g. GIKI Coffee Bar)"
              value={newVendor.name}
              onChange={(e) => setNewVendor({ ...newVendor, name: e.target.value })}
              className="rounded border border-stone-300 bg-white px-2 py-1.5 text-xs text-slate-900 sm:col-span-2"
            />
            <select
              value={newVendor.location_type}
              onChange={(e) => {
                const loc = e.target.value;
                setNewVendor({
                  ...newVendor,
                  location_type: loc,
                  zone_id: loc === "INSIDE_GIKI" ? "TUC_SHOP" : "TOPI_BAZAAR",
                  solo_fee_pkr: loc === "INSIDE_GIKI" ? 60 : 240,
                });
              }}
              className="rounded border border-stone-300 bg-white px-2 py-1.5 text-xs text-slate-900"
            >
              <option value="INSIDE_GIKI">Inside GIKI (Rs. 60 fixed)</option>
              <option value="OUTSIDE_GIKI">Outside GIKI (Distance)</option>
            </select>
            <select
              value={newVendor.zone_id}
              onChange={(e) => setNewVendor({ ...newVendor, zone_id: e.target.value })}
              className="rounded border border-stone-300 bg-white px-2 py-1.5 text-xs text-slate-900"
            >
              {hubZones.map((z) => (
                <option key={z.zone_id} value={z.zone_id}>
                  {z.name}
                </option>
              ))}
            </select>
            <input
              type="text"
              placeholder="Category"
              value={newVendor.category}
              onChange={(e) => setNewVendor({ ...newVendor, category: e.target.value })}
              className="rounded border border-stone-300 bg-white px-2 py-1.5 text-xs text-slate-900"
            />
            <input
              type="number"
              min="60"
              disabled={newVendor.location_type === "INSIDE_GIKI"}
              placeholder="Fee PKR"
              value={newVendor.location_type === "INSIDE_GIKI" ? 60 : newVendor.solo_fee_pkr}
              onChange={(e) => setNewVendor({ ...newVendor, solo_fee_pkr: e.target.value })}
              className="rounded border border-stone-300 bg-white px-2 py-1.5 text-xs text-slate-900 disabled:bg-stone-100"
            />
            <button
              type="submit"
              disabled={!newVendor.name.trim()}
              className="inline-flex items-center justify-center gap-1 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-45"
            >
              <Plus className="h-3.5 w-3.5" /> Add Store
            </button>
          </form>
        )}

      {/* Policy Store & RAG */}
      {!isLala && (
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-3 lg:col-span-7">
          <h2 className="flex items-center gap-2 text-base font-bold text-slate-900">
            <BookOpen className="h-4 w-4 text-sky-700" />
            Shop Policies &amp; Delivery Rules (RAG Knowledge Base)
          </h2>
          <div className="space-y-2.5">
            {policies.map((pol) => (
              <div
                key={pol.policy_id}
                className={`rounded-xl border p-3 text-xs shadow-sm ${
                  pol.visibility === "INTERNAL"
                    ? "border-rose-200 bg-rose-50/50"
                    : "border-stone-200 bg-white"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-mono text-[11px] font-semibold text-sky-700">{pol.policy_id}</span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                        pol.visibility === "INTERNAL"
                          ? "bg-rose-100 text-rose-800"
                          : "bg-emerald-100 text-emerald-800"
                      }`}
                    >
                      {pol.visibility === "INTERNAL" ? "INTERNAL (NEVER SHOWN TO CUSTOMERS)" : "PUBLIC"}
                    </span>
                    <strong className="text-slate-900">{pol.title}</strong>
                  </div>
                  <button
                    type="button"
                    onClick={() => onDeletePolicy(pol.policy_id)}
                    className="text-slate-400 hover:text-rose-600"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
                <p className="mt-1 text-slate-700">{pol.content}</p>
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {pol.tags.map((t) => (
                    <span key={t} className="rounded bg-stone-100 px-1.5 py-0.5 text-[10px] text-slate-600">
                      #{t}
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="space-y-4 lg:col-span-5">
          <form
            onSubmit={handleRunRag}
            className="rounded-xl border border-stone-200 bg-white p-4 shadow-sm"
          >
            <h3 className="mb-2 text-sm font-bold text-slate-900">
              Test Policy Lookup (Cohere Embed + Keyword)
            </h3>
            <div className="flex gap-2">
              <input
                type="text"
                value={ragQuery}
                onChange={(e) => setRagQuery(e.target.value)}
                className="w-full rounded border border-stone-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
              />
              <button
                type="submit"
                disabled={testingRag}
                className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
              >
                <Search className="h-3.5 w-3.5" /> {testingRag ? "..." : "Test"}
              </button>
            </div>
            {ragHits.length > 0 && (
              <div className="mt-3 space-y-2 text-xs">
                {ragHits.map((h) => (
                  <div key={h.policy.policy_id} className="rounded border border-stone-200 bg-stone-50 p-2">
                    <div className="flex justify-between font-semibold text-sky-800">
                      <span>{h.policy.title}</span>
                      <span>score: {h.score}</span>
                    </div>
                    <p className="mt-0.5 text-[11px] text-slate-600">{h.policy.content}</p>
                  </div>
                ))}
              </div>
            )}
          </form>

          <form
            onSubmit={handlePolicySubmit}
            className="space-y-2 rounded-xl border border-stone-200 bg-white p-4 shadow-sm"
          >
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-bold text-slate-900">Add Live Shop Rule / FAQ</h3>
              <select
                value={newPolicy.visibility}
                onChange={(e) => setNewPolicy({ ...newPolicy, visibility: e.target.value })}
                className="rounded border border-stone-300 bg-white px-2 py-1 text-[11px] font-semibold text-slate-800"
              >
                <option value="PUBLIC">PUBLIC (Customer-Visible)</option>
                <option value="INTERNAL">INTERNAL (Hidden from Customers)</option>
              </select>
            </div>
            <input
              type="text"
              placeholder="Rule title (e.g. Exam Night Free Chai)"
              value={newPolicy.title}
              onChange={(e) => setNewPolicy({ ...newPolicy, title: e.target.value })}
              className="w-full rounded border border-stone-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
            />
            <textarea
              rows={3}
              placeholder="Rule text in English or Roman Urdu..."
              value={newPolicy.content}
              onChange={(e) => setNewPolicy({ ...newPolicy, content: e.target.value })}
              className="w-full rounded border border-stone-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
            />
            <input
              type="text"
              placeholder="Tags (comma-separated: discount, exam, chai)"
              value={newPolicy.tags}
              onChange={(e) => setNewPolicy({ ...newPolicy, tags: e.target.value })}
              className="w-full rounded border border-stone-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
            />
            <button
              type="submit"
              className="w-full rounded-lg border border-stone-300 bg-stone-100 py-2 text-xs font-semibold text-slate-900 hover:bg-stone-200"
            >
              Save Policy to DynamoDB
            </button>
          </form>
        </div>
      </div>
      )}
    </div>
  );
}
