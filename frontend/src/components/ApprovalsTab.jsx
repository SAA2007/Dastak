import React, { useEffect, useState } from "react";
import { CheckCircle2, ChevronDown, ChevronUp, Clock, Hand, History, MessageSquare, Send, ShieldAlert, Sparkles, TimerOff, UserCheck, XCircle } from "lucide-react";
import { getRolling24hSlots } from "../utils/slots.js";

const REJECT_CHEATSHEET = [
  {
    label: "Wrong / Unclear Destination",
    reason: "Wrong or unclear hostel/destination name",
    reply:
      "Maazrat! Aapka bataya hua hostel/destination clear nahi hai. Baraye meherbani sahi destination (e.g. Hostel 5, H11, GH/H13, Dept Wing 2, BB Incubation) likh kar dubara order bhej dein.",
  },
  {
    label: "Out of Stock",
    reason: "Item currently out of stock at this store",
    reply:
      "Maazrat! Yeh item abhi is store par available nahi hai. Kya aap kisi aur Tuc/campus store (e.g. Ayan, Raju, Hot & Spicy, Central Cafe) se order karna chahenge?",
  },
  {
    label: "Time Slot Full",
    reason: "Requested delivery wave is full",
    reply:
      "Maazrat! Aapka requested time slot abhi full ho chuka hai. Kya hum aapka order agle slot (7:30 PM ya 10:00 PM) mein schedule kar dein?",
  },
  {
    label: "Outside Delivery Round",
    reason: "Location outside current delivery round",
    reply:
      "Maazrat! Abhi is round mein aapki location cover nahi ho rahi. Agle scheduled campus round ke liye dubara message karein.",
  },
  {
    label: "Duplicate / Test",
    reason: "Duplicate or test order request",
    reply:
      "Yeh duplicate/test request cancel kar di gayi hai. Agar naya order karna ho to store, item aur destination dubara bhej dein.",
  },
];

function HoldCountdown({ expiresAt }) {
  const [secsLeft, setSecsLeft] = useState(null);

  useEffect(() => {
    if (!expiresAt) {
      setSecsLeft(null);
      return;
    }
    const tick = () => {
      const diff = Math.max(0, Math.floor((new Date(expiresAt).getTime() - Date.now()) / 1000));
      setSecsLeft(diff);
    };
    tick();
    const id = setInterval(tick, 1000);
    return () => clearInterval(id);
  }, [expiresAt]);

  if (secsLeft === null) return null;
  const mins = Math.floor(secsLeft / 60);
  const rem = String(secsLeft % 60).padStart(2, "0");
  const urgent = secsLeft < 90;

  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium ${
        urgent ? "border-rose-200 bg-rose-50 text-rose-700" : "border-amber-200 bg-amber-50 text-amber-800"
      }`}
    >
      <Clock className="h-3.5 w-3.5" />
      Hold: {mins}:{rem}
    </span>
  );
}

function buildReceiptDraft(order, destinations, zoneId, slot, subtotal) {
  const destObj = destinations.find((z) => z.zone_id === zoneId);
  const destName = destObj?.name || order.drop_zone_name || "GIKI Campus";
  const room = order.room_or_landmark && order.room_or_landmark !== destName ? ` (${order.room_or_landmark})` : "";
  const deliv = Number(order.est_solo_delivery_pkr || destObj?.solo_delivery_pkr || 60);
  const sub = Number(subtotal ?? order.subtotal_pkr ?? 0);
  const bullets = (order.items || [])
    .map((li) => `• ${li.quantity}x ${li.item_name} — *Rs. ${li.line_total_pkr}*`)
    .join("\n");
  return (
    `*Order Confirmed (${order.vendor_name}):*\n` +
    (bullets ? `${bullets}\n` : "") +
    `• Items Subtotal (excl. delivery): *Rs. ${sub}*\n` +
    `• Delivery Fee: *Rs. ${deliv}*\n` +
    `• Total (COD): *Rs. ${sub + deliv}*\n` +
    `• Destination: *${destName}*${room}\n` +
    `• Delivery Slot (Operator Confirmed): *${slot}*`
  );
}

function PendingOrderCard({
  order,
  allOrders = [],
  destinations,
  activeOperator,
  onApprove,
  onReject,
  onPolishDecline,
  onExpireNow,
  onClaim,
  onNotifyCustomer,
}) {
  const slotOptions = getRolling24hSlots(order.requested_slot);
  const initSlot = order.requested_slot && order.requested_slot !== "N/A" ? order.requested_slot : slotOptions[0].value;
  const initZone =
    order.drop_zone_id && order.drop_zone_id !== "N/A"
      ? order.drop_zone_id
      : destinations[0]?.zone_id || "SENIOR_HOSTELS";
  const initSub = order.subtotal_pkr ?? 0;

  const [replyDraft, setReplyDraft] = useState(
    () => order.ai_reply_draft || buildReceiptDraft(order, destinations, initZone, initSlot, initSub)
  );
  const [manualDraft, setManualDraft] = useState(false);
  const [slot, setSlot] = useState(initSlot);
  const [zoneId, setZoneId] = useState(initZone);
  const [subtotal, setSubtotal] = useState(initSub);
  const [sendWhatsapp, setSendWhatsapp] = useState(true);

  const [rejectOpen, setRejectOpen] = useState(false);
  const [rejectReason, setRejectReason] = useState(REJECT_CHEATSHEET[0].reason);
  const [rejectReply, setRejectReply] = useState(REJECT_CHEATSHEET[0].reply);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [customOpen, setCustomOpen] = useState(false);
  const [customMsg, setCustomMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const customerHistory = allOrders
    .filter((o) => o.customer_key === order.customer_key)
    .slice()
    .sort((a, b) => new Date(a.created_at) - new Date(b.created_at));

  const isMine = !order.assigned_operator_id || order.assigned_operator_id === activeOperator?.operator_id;

  useEffect(() => {
    const s = order.requested_slot && order.requested_slot !== "N/A" ? order.requested_slot : "Express Now (~20m)";
    const z =
      order.drop_zone_id && order.drop_zone_id !== "N/A"
        ? order.drop_zone_id
        : destinations[0]?.zone_id || "SENIOR_HOSTELS";
    const sub = order.subtotal_pkr ?? 0;
    setSlot(s);
    setZoneId(z);
    setSubtotal(sub);
    setManualDraft(false);
    setReplyDraft(order.ai_reply_draft || buildReceiptDraft(order, destinations, z, s, sub));
  }, [order.order_id, order.updated_at]);

  const updateFieldsAndDraft = (nextZone, nextSlot, nextSub) => {
    setZoneId(nextZone);
    setSlot(nextSlot);
    setSubtotal(nextSub);
    if (!manualDraft) {
      setReplyDraft(buildReceiptDraft(order, destinations, nextZone, nextSlot, nextSub));
    }
  };

  const [polishing, setPolishing] = useState(false);

  const handlePolishDecline = async () => {
    if (!onPolishDecline) return;
    setPolishing(true);
    try {
      const res = await onPolishDecline(order.order_id, {
        raw_note: rejectReply.trim() || rejectReason,
        reason: rejectReason,
      });
      if (res?.polished_reply) {
        setRejectReply(res.polished_reply);
      }
    } finally {
      setPolishing(false);
    }
  };

  const handleApprove = async () => {
    setBusy(true);
    try {
      await onApprove(order.order_id, {
        edited_reply: replyDraft,
        requested_slot: slot,
        drop_zone_id: zoneId,
        override_subtotal_pkr: Number(subtotal),
        operator_id: activeOperator?.operator_id,
        operator_name: activeOperator?.name,
        send_whatsapp: sendWhatsapp,
      });
    } finally {
      setBusy(false);
    }
  };

  const handleReject = async () => {
    setBusy(true);
    try {
      await onReject(order.order_id, {
        reason: rejectReason,
        edited_reply: rejectReply,
        operator_id: activeOperator?.operator_id,
        operator_name: activeOperator?.name,
        send_whatsapp: sendWhatsapp,
      });
      setRejectOpen(false);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-stone-100 pb-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs font-bold text-slate-900">{order.order_id}</span>
            <span className="rounded-full bg-stone-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
              {order.customer_alias} · {order.customer_phone_masked}
            </span>
            <span
              className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${
                order.channel === "whatsapp"
                  ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                  : "border-sky-200 bg-sky-50 text-sky-700"
              }`}
            >
              {order.channel === "whatsapp" ? "WhatsApp" : "Simulator"}
            </span>
            {order.assigned_operator_name && (
              <span
                className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                  isMine ? "bg-emerald-100 text-emerald-800" : "bg-slate-100 text-slate-700"
                }`}
              >
                <UserCheck className="h-3 w-3" />
                Assigned: {order.assigned_operator_name}
              </span>
            )}
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Store: <span className="font-semibold text-slate-800">{order.vendor_name}</span> ·{" "}
            <span className="font-mono text-[11px] text-slate-500">{order.ai_provider_used}</span>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <HoldCountdown expiresAt={order.hold_expires_at} />
          {!isMine && activeOperator && (
            <button
              type="button"
              onClick={() =>
                onClaim(order.order_id, {
                  operator_id: activeOperator.operator_id,
                  operator_name: activeOperator.name,
                })
              }
              className="inline-flex items-center gap-1 rounded-lg border border-sky-300 bg-sky-50 px-2.5 py-1 text-[11px] font-semibold text-sky-800 hover:bg-sky-100"
            >
              <Hand className="h-3.5 w-3.5" />
              Claim Task
            </button>
          )}
          {order.hold_expires_at && (
            <button
              type="button"
              onClick={() => onExpireNow(order.order_id)}
              className="inline-flex items-center gap-1 rounded-lg border border-stone-300 bg-stone-50 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-stone-100"
            >
              <TimerOff className="h-3.5 w-3.5 text-amber-600" />
              Test Expiry
            </button>
          )}
        </div>
      </div>

      <div className="mt-3 rounded-lg border border-stone-200 bg-stone-50 p-3">
        <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
          <span className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            <MessageSquare className="h-3.5 w-3.5 text-emerald-700" /> Customer Order Message
          </span>
          <div className="flex items-center gap-1.5">
            {customerHistory.length > 0 && (
              <button
                type="button"
                onClick={() => setHistoryOpen((v) => !v)}
                className="inline-flex items-center gap-1 rounded border border-stone-300 bg-white px-2 py-0.5 text-[11px] font-medium text-slate-700 hover:bg-stone-100"
              >
                <History className="h-3 w-3 text-sky-700" />
                View All Customer Msgs ({customerHistory.length})
                {historyOpen ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
              </button>
            )}
            {onNotifyCustomer && (
              <button
                type="button"
                onClick={() => setCustomOpen((v) => !v)}
                className="inline-flex items-center gap-1 rounded border border-sky-300 bg-sky-50 px-2 py-0.5 text-[11px] font-semibold text-sky-800 hover:bg-sky-100"
              >
                <Send className="h-3 w-3" />
                Send Custom Msg
              </button>
            )}
          </div>
        </div>
        <p className="text-sm font-medium text-slate-900">"{order.raw_message}"</p>

        {historyOpen && (
          <div className="mt-2.5 max-h-52 space-y-2 overflow-y-auto rounded-lg border border-stone-200 bg-white p-2.5 text-xs">
            <div className="text-[10px] font-bold uppercase tracking-wide text-slate-500">
              Full Conversation Thread ({order.customer_alias})
            </div>
            {customerHistory.map((h) => (
              <div key={h.order_id} className="rounded border border-stone-100 bg-stone-50 p-2">
                <div className="flex items-center justify-between text-[10px] text-slate-500">
                  <span className="font-mono font-semibold text-slate-700">{h.order_id} · {h.status}</span>
                  <span>{new Date(h.created_at).toLocaleTimeString()}</span>
                </div>
                <div className="mt-0.5 font-medium text-slate-900">Student: "{h.raw_message}"</div>
                {h.ai_reply_draft && (
                  <div className="mt-1 whitespace-pre-line text-[11px] text-slate-600">
                    <strong className="text-emerald-800">AI:</strong> {h.ai_reply_draft}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        {customOpen && (
          <div className="mt-2.5 flex gap-2 rounded-lg border border-sky-200 bg-white p-2">
            <input
              type="text"
              placeholder="Write custom WhatsApp reply/question to this student..."
              value={customMsg}
              onChange={(e) => setCustomMsg(e.target.value)}
              className="flex-1 rounded border border-stone-300 px-2.5 py-1 text-xs text-slate-900"
            />
            <button
              type="button"
              disabled={busy || !customMsg.trim()}
              onClick={async () => {
                setBusy(true);
                try {
                  await onNotifyCustomer(order.customer_key, customMsg.trim());
                  setCustomMsg("");
                  setCustomOpen(false);
                } finally {
                  setBusy(false);
                }
              }}
              className="inline-flex items-center gap-1 rounded bg-sky-700 px-3 py-1 text-xs font-semibold text-white hover:bg-sky-800 disabled:opacity-50"
            >
              <Send className="h-3 w-3" /> Send
            </button>
          </div>
        )}
      </div>

      <div className="mt-3 grid gap-3 md:grid-cols-2">
        <div className="rounded-lg border border-stone-200 bg-stone-50/70 p-3">
          <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            Items on Temporary Hold
          </div>
          {order.items.length === 0 ? (
            <p className="mt-1 text-xs font-medium text-amber-800">
              {order.operator_note || "No stock locked"}
            </p>
          ) : (
            <ul className="mt-1.5 space-y-1 text-xs text-slate-800">
              {order.items.map((li) => (
                <li key={li.item_id} className="flex justify-between">
                  <span>
                    {li.quantity}x {li.item_name} ({li.weight_kg} kg)
                  </span>
                  <span className="font-mono font-semibold text-emerald-700">Rs. {li.line_total_pkr}</span>
                </li>
              ))}
              <li className="flex justify-between border-t border-stone-200 pt-1 text-[11px] text-slate-600">
                <span>Delivery Fee (fixed inside GIKI / distance outside)</span>
                <span className="font-mono font-semibold text-amber-800">+ Rs. {order.est_solo_delivery_pkr ?? 60}</span>
              </li>
              <li className="flex justify-between font-bold text-slate-900">
                <span>Total COD</span>
                <span className="font-mono">Rs. {Number(subtotal) + Number(order.est_solo_delivery_pkr ?? 60)}</span>
              </li>
            </ul>
          )}
        </div>

        <div className="rounded-lg border border-stone-200 bg-stone-50/70 p-3">
          <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            Verify Price, Slot &amp; Destination
          </div>
          <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-3">
            <div>
              <label className="block text-[10px] font-medium text-slate-600">
                Items Subtotal <span className="text-slate-400">(excl. deliv)</span>
              </label>
              <input
                type="number"
                value={subtotal}
                onChange={(e) => updateFieldsAndDraft(zoneId, slot, e.target.value)}
                className="mt-0.5 w-full rounded border border-stone-300 bg-white px-2 py-1 text-xs text-slate-900"
              />
            </div>
            <div>
              <label className="block text-[10px] font-medium text-slate-600">Delivery Slot (Next 24h)</label>
              <select
                value={slot}
                onChange={(e) => updateFieldsAndDraft(zoneId, e.target.value, subtotal)}
                className="mt-0.5 w-full rounded border border-stone-300 bg-white px-1.5 py-1 text-xs text-slate-900"
              >
                {slotOptions.map((s) => (
                  <option key={s.value} value={s.value}>
                    {s.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[10px] font-medium text-slate-600">Destination</label>
              <select
                value={zoneId}
                onChange={(e) => updateFieldsAndDraft(e.target.value, slot, subtotal)}
                className="mt-0.5 w-full rounded border border-stone-300 bg-white px-1.5 py-1 text-xs text-slate-900"
              >
                {destinations.map((z) => (
                  <option key={z.zone_id} value={z.zone_id}>
                    {z.name}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>
      </div>

      {/* Approval Confirmation Receipt (Only sent if APPROVED!) */}
      <div className="mt-3">
        <div className="mb-1 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <label className="text-[11px] font-semibold uppercase tracking-wide text-emerald-800">
              Approval Receipt Draft (Sent ONLY if you click Approve)
            </label>
            {manualDraft && (
              <button
                type="button"
                onClick={() => {
                  setManualDraft(false);
                  setReplyDraft(buildReceiptDraft(order, destinations, zoneId, slot, subtotal));
                }}
                className="rounded border border-emerald-300 bg-emerald-50 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-800 hover:bg-emerald-100"
              >
                Sync Draft with Fields
              </button>
            )}
          </div>
          <label className="flex items-center gap-1.5 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={sendWhatsapp}
              onChange={(e) => setSendWhatsapp(e.target.checked)}
              className="rounded border-stone-300"
            />
            Send on WhatsApp
          </label>
        </div>
        <textarea
          rows={3}
          value={replyDraft}
          onChange={(e) => {
            setManualDraft(true);
            setReplyDraft(e.target.value);
          }}
          className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-emerald-600 focus:outline-none"
        />
      </div>

      {/* Separate Rejection Cheatsheet & Preview (Sent ONLY if you click Confirm Reject!) */}
      {rejectOpen && (
        <div className="mt-3 rounded-xl border border-rose-200 bg-rose-50 p-3.5 space-y-2.5">
          <div className="flex items-center gap-2 text-xs font-bold text-rose-900">
            <ShieldAlert className="h-4 w-4 text-rose-600" />
            Operator Rejection Cheatsheet (Replaces approval receipt &amp; releases held stock)
          </div>

          <div className="flex flex-wrap gap-1.5">
            {REJECT_CHEATSHEET.map((item) => (
              <button
                key={item.label}
                type="button"
                onClick={() => {
                  setRejectReason(item.reason);
                  setRejectReply(item.reply);
                }}
                className={`rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition ${
                  rejectReason === item.reason
                    ? "border-rose-600 bg-rose-600 text-white"
                    : "border-rose-200 bg-white text-rose-800 hover:bg-rose-100"
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>

          <div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label className="block text-[10px] font-semibold text-rose-900">
                Type a rough note or pick above, then review before sending:
              </label>
              <button
                type="button"
                disabled={polishing || busy}
                onClick={handlePolishDecline}
                className="inline-flex items-center gap-1 rounded-md border border-violet-300 bg-violet-50 px-2.5 py-1 text-[11px] font-semibold text-violet-800 hover:bg-violet-100 disabled:opacity-50"
              >
                <Sparkles className="h-3 w-3" />
                {polishing ? "Polishing..." : "AI Polish Draft"}
              </button>
            </div>
            <textarea
              rows={3}
              placeholder="Write short note (e.g. 'zinger out of stock till 9pm, try Ayan') and click AI Polish Draft..."
              value={rejectReply}
              onChange={(e) => setRejectReply(e.target.value)}
              className="mt-1 w-full rounded-lg border border-rose-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
            />
          </div>

          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setRejectOpen(false)}
              className="rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs text-slate-700 hover:bg-stone-50"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={handleReject}
              className="rounded-lg bg-rose-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
            >
              Confirm Reject &amp; Send Decline Msg
            </button>
          </div>
        </div>
      )}

      <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
        <button
          type="button"
          disabled={busy}
          onClick={() => setRejectOpen((v) => !v)}
          className="inline-flex items-center gap-1.5 rounded-lg border border-rose-300 bg-rose-50 px-3.5 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-50"
        >
          <XCircle className="h-4 w-4" />
          Decline / Cheatsheet
        </button>
        <button
          type="button"
          disabled={busy || !isMine}
          onClick={handleApprove}
          title={!isMine ? "Claim this task first before approving" : ""}
          className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-40"
        >
          <CheckCircle2 className="h-4 w-4" />
          {busy ? "Processing..." : isMine ? "Approve & Send Receipt" : `Assigned to ${order.assigned_operator_name}`}
        </button>
      </div>
    </div>
  );
}

export default function ApprovalsTab({
  orders,
  zones,
  activeOperator,
  onApprove,
  onReject,
  onPolishDecline,
  onExpireNow,
  onClaim,
  onNotifyCustomer,
}) {
  const [filter, setFilter] = useState("ALL");
  const [queueScope, setQueueScope] = useState("MINE");
  const destinations = zones.filter((z) => z.zone_type !== "VENDOR_HUB");

  const isLala = (activeOperator?.role || "").toLowerCase() === "lala";
  const allPending = orders.filter((o) => o.status === "PENDING_APPROVAL" || o.status === "NEEDS_INFO");
  const myPending = isLala
    ? allPending
    : allPending.filter(
        (o) => !o.assigned_operator_id || !activeOperator || o.assigned_operator_id === activeOperator.operator_id
      );
  const visiblePending = queueScope === "MINE" ? myPending : allPending;

  const history = orders.filter((o) => o.status !== "PENDING_APPROVAL" && o.status !== "NEEDS_INFO");
  const filteredHistory = filter === "ALL" ? history : history.filter((o) => o.status === filter);

  return (
    <div className="space-y-6">
      <div>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-slate-900">
              {isLala
                ? `${activeOperator?.assigned_vendor_name || "My Store"} Approvals (${allPending.length})`
                : queueScope === "MINE"
                ? `My Assigned Approvals (${myPending.length})`
                : `All Team Approvals (${allPending.length})`}
            </h2>
            <p className="text-xs text-slate-500">
              {isLala
                ? `Lala Sub-Operator View: scoped exclusively to ${activeOperator?.assigned_vendor_name}.`
                : `Tasks are assigned exclusively to 1 Operator (${activeOperator?.name || "Sign in above"}) so two team members never edit the same order.`}
            </p>
          </div>

          <div className="flex gap-1.5">
            <button
              type="button"
              onClick={() => setQueueScope("MINE")}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                queueScope === "MINE"
                  ? "bg-emerald-700 text-white"
                  : "border border-stone-300 bg-white text-slate-700"
              }`}
            >
              My Tasks ({myPending.length})
            </button>
            <button
              type="button"
              onClick={() => setQueueScope("ALL")}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                queueScope === "ALL"
                  ? "bg-slate-900 text-white"
                  : "border border-stone-300 bg-white text-slate-700"
              }`}
            >
              All Team ({allPending.length})
            </button>
          </div>
        </div>

        {visiblePending.length === 0 ? (
          <div className="rounded-xl border border-dashed border-stone-300 bg-white p-8 text-center text-sm text-slate-500">
            {queueScope === "MINE" && allPending.length > 0
              ? `No tasks assigned to ${activeOperator?.name}. Switch to "All Team" to view or claim other operators' tasks.`
              : "No orders waiting for approval right now."}
          </div>
        ) : (
          <div className="space-y-4">
            {visiblePending.map((order) => (
              <PendingOrderCard
                key={order.order_id}
                order={order}
                allOrders={orders}
                destinations={destinations}
                activeOperator={activeOperator}
                onApprove={onApprove}
                onReject={onReject}
                onPolishDecline={onPolishDecline}
                onExpireNow={onExpireNow}
                onClaim={onClaim}
                onNotifyCustomer={onNotifyCustomer}
              />
            ))}
          </div>
        )}
      </div>

      <div>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-bold text-slate-900">Orders &amp; Responded Chats ({history.length})</h2>
          <div className="flex flex-wrap gap-1.5">
            {["ALL", "APPROVED", "DISPATCHED", "DELIVERED", "AUTO_REPLIED", "OP_MESSAGE", "REJECTED", "EXPIRED"].map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => setFilter(st)}
                className={`rounded-lg px-2.5 py-1 text-xs font-medium ${
                  filter === st
                    ? "bg-slate-900 text-white"
                    : "border border-stone-300 bg-white text-slate-700 hover:bg-stone-100"
                }`}
              >
                {st}
              </button>
            ))}
          </div>
        </div>

        <div className="overflow-x-auto rounded-xl border border-stone-200 bg-white shadow-sm">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-stone-200 bg-stone-50 text-slate-600">
              <tr>
                <th className="px-3 py-2.5">ID</th>
                <th className="px-3 py-2.5">Customer (Masked)</th>
                <th className="px-3 py-2.5">Order / Chat &amp; AI Reply Sent</th>
                <th className="px-3 py-2.5">Destination &amp; Slot</th>
                <th className="px-3 py-2.5">Items Subtotal (excl. deliv)</th>
                <th className="px-3 py-2.5">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-100 text-slate-800">
              {filteredHistory.map((o) => (
                <tr key={o.order_id} className="align-top hover:bg-stone-50">
                  <td className="px-3 py-2.5 font-mono font-semibold text-slate-900">{o.order_id}</td>
                  <td className="px-3 py-2.5">
                    <div className="font-medium text-slate-900">{o.customer_alias}</div>
                    <div className="text-[11px] text-slate-500">{o.customer_phone_masked}</div>
                  </td>
                  <td className="max-w-md px-3 py-2.5">
                    <div className="font-medium text-slate-900">
                      {o.items.map((li) => `${li.quantity}x ${li.item_name}`).join(", ") || `"${o.raw_message}"`}
                    </div>
                    {o.ai_reply_draft && (
                      <div className="mt-1 whitespace-pre-line rounded border border-stone-200 bg-stone-50 px-2 py-1 text-[11px] text-slate-600">
                        <strong className="text-slate-800">Reply sent:</strong> {o.ai_reply_draft}
                      </div>
                    )}
                  </td>
                  <td className="px-3 py-2.5">
                    <div>{o.drop_zone_name}</div>
                    <div className="text-[11px] text-slate-500">{o.requested_slot}</div>
                  </td>
                  <td className="px-3 py-2.5 font-mono">
                    <div>Rs. {o.subtotal_pkr}</div>
                    {o.est_solo_delivery_pkr > 0 && (
                      <div className="text-[10px] text-slate-500">+ Rs. {o.est_solo_delivery_pkr} deliv</div>
                    )}
                  </td>
                  <td className="px-3 py-2.5">
                    <span
                      className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                        o.status === "APPROVED" || o.status === "DELIVERED"
                          ? "bg-emerald-100 text-emerald-800"
                          : o.status === "DISPATCHED" || o.status === "OP_MESSAGE"
                          ? "bg-sky-100 text-sky-800"
                          : o.status === "AUTO_REPLIED"
                          ? "bg-indigo-100 text-indigo-800"
                          : o.status === "REJECTED"
                          ? "bg-rose-100 text-rose-800"
                          : "bg-amber-100 text-amber-800"
                      }`}
                    >
                      {o.status}
                    </span>
                    {o.rejection_reason && (
                      <div className="mt-0.5 text-[10px] text-rose-700">{o.rejection_reason}</div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
