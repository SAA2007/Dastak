import React, { useState } from "react";
import { Send, X } from "lucide-react";

const PRESETS = [
  {
    label: "Greeting -> Service Categories",
    text: "hi",
  },
  {
    label: "Which Shops Do You Support?",
    text: "which shops do you support?",
  },
  {
    label: "Ambiguous Item (Asks Which Store)",
    text: "one zinger",
  },
  {
    label: "Ayan Tuc Zinger -> Hostel 5",
    text: "Ayan se 1 zinger burger Hostel 5 mein 10 PM bhej dein",
  },
  {
    label: "Raju Chai -> Dept Wing 2 (FCSE)",
    text: "Raju se 1 chai flask Department Wing 2 FCSE mein 7:30 PM bhej dein",
  },
  {
    label: "Send Order History",
    text: "Send order history",
  },
];

export default function SimulatorModal({ open, onClose, onSend }) {
  const [senderId, setSenderId] = useState("sim_923001110099");
  const [message, setMessage] = useState(PRESETS[0].text);
  const [busy, setBusy] = useState(false);

  if (!open) return null;

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!message.trim()) return;
    setBusy(true);
    try {
      await onSend({ sender_id: senderId, message, channel: "simulator" });
      onClose();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4">
      <div className="max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-2xl border border-stone-200 bg-white p-5 shadow-xl">
        <div className="flex items-center justify-between border-b border-stone-200 pb-3">
          <div>
            <h3 className="text-sm font-bold text-slate-900">
              Test Incoming Customer Message
            </h3>
            <p className="text-[11px] text-slate-500">
              Backup simulator using the exact same pipeline as live WhatsApp.
            </p>
          </div>
          <button type="button" onClick={onClose} className="text-slate-400 hover:text-slate-700">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-3 flex flex-wrap gap-1.5">
          {PRESETS.map((p) => (
            <button
              key={p.label}
              type="button"
              onClick={() => setMessage(p.text)}
              className="rounded-lg border border-stone-300 bg-stone-50 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-stone-100"
            >
              {p.label}
            </button>
          ))}
        </div>

        <form onSubmit={handleSubmit} className="mt-4 space-y-3">
          <div>
            <label className="block text-xs font-medium text-slate-700">Simulated Sender ID (auto-masked)</label>
            <input
              type="text"
              value={senderId}
              onChange={(e) => setSenderId(e.target.value)}
              className="mt-1 w-full rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs text-slate-900"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Message (Roman Urdu / English)</label>
            <textarea
              rows={3}
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              className="mt-1 w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm text-slate-900"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-stone-300 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-stone-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
            >
              <Send className="h-3.5 w-3.5" />
              {busy ? "Processing..." : "Send Test Message"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
