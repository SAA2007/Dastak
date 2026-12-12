import React, { useState } from "react";
import { KeyRound, Lock, LogOut, ShieldCheck, X } from "lucide-react";

export default function OperatorModal({ open, onClose, operators = [], activeOperator, onLogin, onLogout, required = false }) {
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (!open) return null;

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!username.trim() || !password) return;
    setError("");
    setBusy(true);
    try {
      await onLogin({ username: username.trim(), password });
      setPassword("");
      onClose();
    } catch (err) {
      setError(err.message || "Invalid username or password.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="max-h-[90vh] w-full max-w-md overflow-y-auto rounded-2xl border border-stone-200 bg-white p-5 shadow-xl">
        <div className="flex items-center justify-between border-b border-stone-200 pb-3">
          <div>
            <h3 className="flex items-center gap-2 text-sm font-bold text-slate-900">
              <KeyRound className="h-4 w-4 text-emerald-700" />
              Operator &amp; Admin Sign-In
            </h3>
            <p className="text-[11px] text-slate-500">
              Sign in with your assigned username &amp; password. Admins manage new accounts in the Admin tab.
            </p>
          </div>
          {!required && (
            <button type="button" onClick={onClose} className="text-slate-400 hover:text-slate-700">
              <X className="h-5 w-5" />
            </button>
          )}
        </div>

        <form onSubmit={handleSubmit} className="mt-4 space-y-3">
          {error && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-700">
              {error}
            </div>
          )}

          <div>
            <label className="mb-1 block text-[11px] font-semibold text-slate-700">Username</label>
            <input
              type="text"
              autoFocus
              placeholder="admin or op2"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-emerald-600 focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-semibold text-slate-700">Password</label>
            <div className="relative">
              <Lock className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-400" />
              <input
                type="password"
                placeholder="Enter password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full rounded-lg border border-stone-300 bg-white py-2 pl-8 pr-3 text-xs text-slate-900 focus:border-emerald-600 focus:outline-none"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={busy || !username.trim() || !password}
            className="w-full rounded-lg bg-emerald-700 px-3 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-50"
          >
            {busy ? "Verifying..." : "Sign In"}
          </button>

          <div className="rounded-lg border border-stone-200 bg-stone-50 p-2.5 text-[11px] text-slate-600">
            <div className="flex items-center gap-1 font-semibold text-slate-800">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-700" />
              Active Accounts ({operators.length}):
            </div>
            <div className="mt-1 flex flex-wrap gap-1.5">
              {operators.map((op) => (
                <button
                  key={op.operator_id}
                  type="button"
                  onClick={() => {
                    const uname = op.username || op.operator_id;
                    setUsername(uname);
                    if (uname === "admin" || uname === "op2" || uname === "lala") setPassword("1234");
                  }}
                  className="rounded border border-stone-300 bg-white px-2 py-0.5 font-mono text-[10px] text-slate-700 hover:bg-stone-100"
                >
                  {op.username || op.name} ({op.role}
                  {op.assigned_vendor_name ? ` · ${op.assigned_vendor_name}` : ""})
                </button>
              ))}
            </div>
            <div className="mt-1.5 text-[10px] text-slate-400">
              Demo credentials: <code className="text-slate-600">admin / 1234</code> · <code className="text-slate-600">op2 / 1234</code> ·{" "}
              <code className="text-slate-600">lala / 1234</code>
            </div>
          </div>
        </form>

        {activeOperator && (
          <div className="mt-4 flex items-center justify-between border-t border-stone-200 pt-3">
            <span className="text-[11px] text-slate-500">
              Signed in as <strong className="text-slate-800">{activeOperator.name}</strong> ({activeOperator.role})
            </span>
            <button
              type="button"
              onClick={() => {
                onLogout();
                onClose();
              }}
              className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
            >
              <LogOut className="h-3 w-3" /> Sign Out
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
