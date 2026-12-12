import React, { useState } from "react";
import { Eye, MessageCircle, PhoneCall, Send, ShieldCheck, UserCheck } from "lucide-react";

export default function CustomersTab({ customers, showMoney = true, onRevealContact, onNotifyCustomer }) {
  const [revealed, setRevealed] = useState({});
  const [pingTarget, setPingTarget] = useState(null);
  const [pingMsg, setPingMsg] = useState(
    "Assalam o alaikum! Aapka order drop location par aa gaya hai, baraye meherbani pickup kar lein."
  );
  const [busyKey, setBusyKey] = useState(null);
  const [composerKey, setComposerKey] = useState("");
  const [composerText, setComposerText] = useState("");
  const [sendingCustom, setSendingCustom] = useState(false);

  const selectedComposerCustomer = composerKey || customers[0]?.customer_key || "";

  const handleCustomSend = async (e) => {
    e.preventDefault();
    if (!selectedComposerCustomer || !composerText.trim()) return;
    setSendingCustom(true);
    try {
      await onNotifyCustomer(selectedComposerCustomer, composerText.trim());
      setComposerText("");
    } finally {
      setSendingCustom(false);
    }
  };

  const handleReveal = async (customerKey) => {
    setBusyKey(customerKey);
    try {
      const res = await onRevealContact(customerKey);
      setRevealed((prev) => ({
        ...prev,
        [customerKey]: res.phone_for_pickup_call || res.note || "Use WhatsApp Ping",
      }));
    } finally {
      setBusyKey(null);
    }
  };

  const handleSendPing = async (customerKey) => {
    if (!pingMsg.trim()) return;
    setBusyKey(customerKey);
    try {
      await onNotifyCustomer(customerKey, pingMsg.trim());
      setPingTarget(null);
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-900">
        <span className="inline-flex items-center gap-2 font-medium">
          <ShieldCheck className="h-4 w-4 text-emerald-700" />
          Customer Moderation &amp; Pickup Contacts: view full chat transcripts, send custom WhatsApp messages anytime, or reveal phone numbers for pickup calls.
        </span>
      </div>

      {customers.length > 0 && (
        <form
          onSubmit={handleCustomSend}
          className="flex flex-wrap items-center gap-2 rounded-xl border border-stone-200 bg-white p-3 shadow-sm"
        >
          <span className="inline-flex items-center gap-1.5 text-xs font-bold text-slate-800">
            <MessageCircle className="h-4 w-4 text-emerald-700" />
            Custom WhatsApp Msg:
          </span>
          <select
            value={selectedComposerCustomer}
            onChange={(e) => setComposerKey(e.target.value)}
            className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
          >
            {customers.map((c) => (
              <option key={c.customer_key} value={c.customer_key}>
                {c.customer_alias} ({c.customer_phone_masked})
              </option>
            ))}
          </select>
          <input
            type="text"
            placeholder="Type any custom update, correction, or question to send directly on WhatsApp..."
            value={composerText}
            onChange={(e) => setComposerText(e.target.value)}
            className="min-w-[220px] flex-1 rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs text-slate-900"
          />
          <button
            type="submit"
            disabled={sendingCustom || !composerText.trim()}
            className="inline-flex items-center gap-1 rounded-lg bg-emerald-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" />
            {sendingCustom ? "Sending..." : "Send Msg"}
          </button>
        </form>
      )}

      {customers.length === 0 ? (
        <div className="rounded-xl border border-dashed border-stone-300 bg-white p-8 text-center text-sm text-slate-500">
          No customer threads recorded yet.
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {customers.map((c) => {
            const revVal = revealed[c.customer_key];
            const isDialable = Boolean(revVal && revVal.startsWith("+"));
            return (
              <div key={c.customer_key} className="rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
                <div className="flex flex-wrap items-start justify-between gap-2 border-b border-stone-100 pb-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <UserCheck className="h-4 w-4 text-emerald-700" />
                      <span className="text-sm font-bold text-slate-900">{c.customer_alias}</span>
                      <span className="rounded-full bg-stone-100 px-2 py-0.5 font-mono text-[11px] text-slate-600">
                        {c.customer_key}
                      </span>
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-600">
                      <span>
                        Contact:{" "}
                        <strong className="font-mono text-slate-900">
                          {revVal || c.customer_phone_masked}
                        </strong>
                      </span>
                      {isDialable && (
                        <a
                          href={`tel:${revVal}`}
                          className="inline-flex items-center gap-1 rounded bg-emerald-700 px-2 py-0.5 text-[11px] font-semibold text-white"
                        >
                          <PhoneCall className="h-3 w-3" /> Dial
                        </a>
                      )}
                    </div>
                  </div>

                  <div className="text-right text-xs">
                    <div className="font-semibold text-slate-900">
                      {c.order_count} order(s) · {c.inquiry_count} chat(s)
                    </div>
                    {showMoney && <div className="font-mono text-emerald-700">Confirmed: Rs. {c.total_spent_pkr}</div>}
                  </div>
                </div>

                <div className="mt-2.5 text-xs text-slate-600">
                  Last destination: <strong className="text-slate-900">{c.last_zone_name || "Pending"}</strong>
                </div>

                {/* Chat & Order Moderation Timeline */}
                <div className="mt-3 max-h-64 space-y-2 overflow-y-auto rounded-lg border border-stone-200 bg-stone-50 p-2.5 text-xs">
                  {c.recent_orders.map((ro) => (
                    <div
                      key={ro.order_id}
                      className="rounded-lg border border-stone-200 bg-white p-2.5 shadow-2xs"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <span className="font-mono text-[11px] font-bold text-slate-900">{ro.order_id}</span>{" "}
                          <span className="text-[11px] text-slate-500">
                            · {ro.vendor_name.replace(" (Synthetic)", "")} · {ro.requested_slot}
                          </span>
                        </div>
                        <span
                          className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                            ro.status === "APPROVED" || ro.status === "DISPATCHED" || ro.status === "DELIVERED"
                              ? "bg-emerald-100 text-emerald-800"
                              : ro.status === "OP_MESSAGE"
                              ? "bg-sky-100 text-sky-800"
                              : ro.status === "AUTO_REPLIED"
                              ? "bg-indigo-100 text-indigo-800"
                              : ro.status === "REJECTED"
                              ? "bg-rose-100 text-rose-800"
                              : "bg-amber-100 text-amber-800"
                          }`}
                        >
                          {ro.status}
                        </span>
                      </div>
                      <div className="mt-1 text-slate-900">
                        <strong>{ro.status === "OP_MESSAGE" ? "Outbound:" : "Customer:"}</strong> "{ro.raw_message || ro.items_text}"
                      </div>
                      {ro.ai_reply_draft && (
                        <div
                          className={`mt-1 whitespace-pre-line rounded border px-2 py-1 text-[11px] text-slate-800 ${
                            ro.status === "OP_MESSAGE"
                              ? "border-sky-200 bg-sky-50/80"
                              : "border-indigo-100 bg-indigo-50/70"
                          }`}
                        >
                          <strong className={ro.status === "OP_MESSAGE" ? "text-sky-900" : "text-indigo-900"}>
                            {ro.status === "OP_MESSAGE" ? "Operator Sent:" : "Bot Reply:"}
                          </strong>{" "}
                          {ro.ai_reply_draft}
                        </div>
                      )}
                    </div>
                  ))}
                </div>

                {pingTarget === c.customer_key && (
                  <div className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 p-2.5">
                    <textarea
                      rows={2}
                      value={pingMsg}
                      onChange={(e) => setPingMsg(e.target.value)}
                      className="w-full rounded border border-stone-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                    />
                    <div className="mt-2 flex justify-end gap-2">
                      <button
                        type="button"
                        onClick={() => setPingTarget(null)}
                        className="rounded border border-stone-300 bg-white px-2.5 py-1 text-xs text-slate-700"
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        disabled={busyKey === c.customer_key}
                        onClick={() => handleSendPing(c.customer_key)}
                        className="inline-flex items-center gap-1 rounded bg-emerald-700 px-3 py-1 text-xs font-semibold text-white hover:bg-emerald-800"
                      >
                        <Send className="h-3 w-3" /> Send WhatsApp Message
                      </button>
                    </div>
                  </div>
                )}

                <div className="mt-3 flex flex-wrap justify-end gap-2">
                  {!revVal && (
                    <button
                      type="button"
                      disabled={busyKey === c.customer_key}
                      onClick={() => handleReveal(c.customer_key)}
                      className="inline-flex items-center gap-1 rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-stone-50"
                    >
                      <Eye className="h-3.5 w-3.5 text-slate-500" />
                      Reveal for Pickup Call
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => setPingTarget(pingTarget === c.customer_key ? null : c.customer_key)}
                    className="inline-flex items-center gap-1 rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800"
                  >
                    <MessageCircle className="h-3.5 w-3.5" />
                    Message / Ping Pickup
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
