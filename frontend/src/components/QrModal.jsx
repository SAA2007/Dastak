import React, { useEffect, useState } from "react";
import { Loader2, QrCode, Smartphone, X } from "lucide-react";
import { api } from "../api.js";

export default function QrModal({ open, onClose, whatsapp, onRefresh }) {
  const [liveWa, setLiveWa] = useState(whatsapp);
  const [phoneInput, setPhoneInput] = useState("");
  const [pairErr, setPairErr] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setLiveWa(whatsapp);
  }, [whatsapp]);

  useEffect(() => {
    if (!open) return;
    let active = true;
    const poll = async () => {
      try {
        const res = await api.getWhatsappStatus();
        if (active) {
          setLiveWa(res);
          if (res.connected && onRefresh) onRefresh();
        }
      } catch {
        // ignore transient poll errors
      }
    };
    poll();
    const id = setInterval(poll, 2000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, [open, onRefresh]);

  if (!open) return null;

  const wa = liveWa || whatsapp || {};
  const isSyncing =
    !wa.connected &&
    typeof wa.state === "string" &&
    (wa.state.startsWith("AUTHENTICATED") || wa.state.startsWith("SYNCING"));

  const handlePairCode = async (e) => {
    e.preventDefault();
    setPairErr("");
    setBusy(true);
    try {
      const res = await api.requestWhatsappPairCode(phoneInput);
      setLiveWa((prev) => ({
        ...(prev || {}),
        state: "WAITING_FOR_PAIRING_CODE",
        pairing_code: res.pairing_code,
      }));
    } catch (err) {
      setPairErr(err.message || "Could not request pairing code");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4">
      <div className="max-h-[90vh] w-full max-w-md overflow-y-auto rounded-2xl border border-stone-200 bg-white p-5 text-center shadow-xl">
        <div className="flex items-center justify-between border-b border-stone-200 pb-3">
          <h3 className="flex items-center gap-2 text-sm font-bold text-slate-900">
            <QrCode className="h-4 w-4 text-emerald-700" />
            WhatsApp Business Bridge
          </h3>
          <button type="button" onClick={onClose} className="text-slate-400 hover:text-slate-700">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="mt-4 space-y-3">
          <div className="text-xs text-slate-600">
            Bridge State: <strong className="text-slate-900">{wa.state || "UNKNOWN"}</strong>
          </div>
          {wa.connected ? (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm font-medium text-emerald-800">
              Connected ({wa.phone_masked || "Demo WhatsApp"}). Customers can message this number directly.
            </div>
          ) : isSyncing ? (
            <div className="flex flex-col items-center gap-2 rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
              <Loader2 className="h-6 w-6 animate-spin text-amber-700" />
              <div className="font-semibold">QR Scanned! Syncing WhatsApp Web session...</div>
              <div className="text-amber-700">This usually takes 10–30 seconds on first link.</div>
            </div>
          ) : wa.pairing_code ? (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 space-y-2">
              <div className="text-xs font-semibold text-emerald-900">
                Enter this 8-character code in WhatsApp → Linked Devices → Link with phone number:
              </div>
              <div className="font-mono text-2xl font-bold tracking-widest text-slate-900">
                {wa.pairing_code}
              </div>
            </div>
          ) : wa.qr_data_url ? (
            <div className="flex flex-col items-center gap-2">
              <img
                src={wa.qr_data_url}
                alt="WhatsApp Link QR Code"
                className="h-60 w-60 rounded-xl border border-stone-300 bg-white p-2"
              />
              <p className="text-xs text-slate-600">
                On your extra phone: WhatsApp → Linked Devices → Link a Device → Scan this QR.
              </p>
            </div>
          ) : (
            <div className="rounded-xl border border-stone-200 bg-stone-50 p-4 text-xs text-slate-600">
              Initializing WhatsApp Web session — waiting for fresh QR code...
            </div>
          )}

          {!wa.connected && (
            <form onSubmit={handlePairCode} className="border-t border-stone-200 pt-3 text-left space-y-2">
              <label className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-700">
                <Smartphone className="h-3.5 w-3.5 text-emerald-700" />
                Alternative: Link via Phone Number Code (recommended if QR disconnects)
              </label>
              <div className="flex gap-2">
                <input
                  type="text"
                  placeholder="923001234567 (with country code)"
                  value={phoneInput}
                  onChange={(e) => setPhoneInput(e.target.value)}
                  className="flex-1 rounded-lg border border-stone-300 px-2.5 py-1.5 text-xs text-slate-900 focus:border-emerald-600 focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={busy || !phoneInput.trim()}
                  className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
                >
                  {busy ? "..." : "Get Code"}
                </button>
              </div>
              {pairErr && <div className="text-[11px] text-rose-700">{pairErr}</div>}
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
