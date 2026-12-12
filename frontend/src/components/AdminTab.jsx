import React, { useEffect, useState } from "react";
import { KeyRound, ShieldAlert, ShieldCheck, Trash2, UserCheck, UserPlus } from "lucide-react";

export default function AdminTab({
  operators = [],
  vendors = [],
  activeOperator,
  onCreateOperator,
  onDeleteOperator,
  onChangePassword,
  onSwitchAccount,
  onResetDemo,
}) {
  const isAdmin = (activeOperator?.role || "").toLowerCase() === "admin";
  const isLala = (activeOperator?.role || "").toLowerCase() === "lala";
  const [username, setUsername] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("Operator");
  const [assignedVendorId, setAssignedVendorId] = useState(vendors[0]?.vendor_id || "v_ayan");
  const [busy, setBusy] = useState(false);
  const [createErr, setCreateErr] = useState("");

  useEffect(() => {
    if (vendors.length > 0 && !vendors.some((v) => v.vendor_id === assignedVendorId)) {
      setAssignedVendorId(vendors[0].vendor_id);
    }
  }, [vendors, assignedVendorId]);

  const [currPw, setCurrPw] = useState("");
  const [nextPw, setNextPw] = useState("");
  const [pwBusy, setPwBusy] = useState(false);
  const [pwError, setPwError] = useState("");

  const handlePasswordChange = async (e) => {
    e.preventDefault();
    if (!activeOperator || !currPw || nextPw.length < 4) return;
    setPwError("");
    setPwBusy(true);
    try {
      await onChangePassword(activeOperator.operator_id, {
        current_password: currPw,
        new_password: nextPw,
      });
      setCurrPw("");
      setNextPw("");
    } catch (err) {
      setPwError(err.message || "Could not update password.");
    } finally {
      setPwBusy(false);
    }
  };

  const handleCreate = async (e) => {
    e.preventDefault();
    setCreateErr("");
    if (!username.trim() || !name.trim() || password.length < 4) {
      setCreateErr("Enter username, display name, and password (at least 4 characters).");
      return;
    }
    setBusy(true);
    try {
      await onCreateOperator({
        username: username.trim().toLowerCase(),
        name: name.trim(),
        password,
        role,
        assigned_vendor_id: role === "Lala" ? assignedVendorId : null,
        admin_operator_id: activeOperator.operator_id,
      });
      setUsername("");
      setName("");
      setPassword("");
      setRole("Operator");
    } catch (err) {
      setCreateErr(err.message || "Could not create operator account.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div
        className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3 text-xs ${
          isAdmin
            ? "border-emerald-200 bg-emerald-50 text-emerald-950"
            : "border-amber-200 bg-amber-50 text-amber-950"
        }`}
      >
        <div className="flex items-center gap-2">
          {isAdmin ? (
            <ShieldCheck className="h-4 w-4 text-emerald-700" />
          ) : (
            <ShieldAlert className="h-4 w-4 text-amber-700" />
          )}
          <span>
            {isAdmin ? (
              <>
                Logged in with <strong>Admin</strong> privileges ({activeOperator?.name}). Full system control — create Operators or store-scoped Lalas, manage vendors, and reset demo data.
              </>
            ) : isLala ? (
              <>
                Signed in as <strong>Lala Sub-Operator</strong> ({activeOperator?.name}) scoped exclusively to{" "}
                <strong>{activeOperator?.assigned_vendor_name || "Assigned Store"}</strong>. Change your password below or manage your shop.
              </>
            ) : (
              <>
                Signed in as <strong>{activeOperator?.name || "Operator"}</strong> ({activeOperator?.role || "Operator"}). You can handle customer messages, approvals, riders, add vendors &amp; audits. Only an <strong>Admin</strong> manages accounts.
              </>
            )}
          </span>
        </div>
        {!isAdmin && (
          <button
            type="button"
            onClick={onSwitchAccount}
            className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-3 py-1.5 font-semibold text-white hover:bg-slate-800"
          >
            <KeyRound className="h-3.5 w-3.5" />
            Sign In as Admin
          </button>
        )}
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        {isAdmin && (
        <div className="space-y-3 lg:col-span-7">
          <h2 className="flex items-center gap-2 text-base font-bold text-slate-900">
            <UserCheck className="h-4 w-4 text-emerald-700" />
            Registered Operators ({operators.length})
          </h2>

          <div className="overflow-hidden rounded-xl border border-stone-200 bg-white shadow-sm">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-stone-200 bg-stone-50 text-slate-600">
                <tr>
                  <th className="px-3 py-2.5">Username</th>
                  <th className="px-3 py-2.5">Display Name</th>
                  <th className="px-3 py-2.5">Role</th>
                  <th className="px-3 py-2.5">Last Active</th>
                  <th className="px-3 py-2.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100 text-slate-800">
                {operators.map((op) => {
                  const isSelf = activeOperator?.operator_id === op.operator_id;
                  return (
                    <tr key={op.operator_id} className="hover:bg-stone-50">
                      <td className="px-3 py-2.5 font-mono font-semibold text-slate-900">
                        {op.username || op.operator_id}
                      </td>
                      <td className="px-3 py-2.5 font-medium">
                        {op.name}
                        {isSelf && (
                          <span className="ml-1.5 rounded bg-emerald-100 px-1.5 py-0.5 text-[10px] font-bold text-emerald-800">
                            You
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-2.5">
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                            (op.role || "").toLowerCase() === "admin"
                              ? "bg-violet-100 text-violet-800"
                              : (op.role || "").toLowerCase() === "lala"
                              ? "bg-amber-100 text-amber-800"
                              : "bg-stone-100 text-slate-700"
                          }`}
                        >
                          {op.role}
                        </span>
                        {op.assigned_vendor_name && (
                          <div className="mt-0.5 text-[10px] font-medium text-amber-700">
                            Store: {op.assigned_vendor_name}
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-2.5 text-[11px] text-slate-500">
                        {op.last_active_at ? new Date(op.last_active_at).toLocaleString() : "—"}
                      </td>
                      <td className="px-3 py-2.5 text-right">
                        {isAdmin && !isSelf ? (
                          <button
                            type="button"
                            onClick={() => onDeleteOperator(op.operator_id, activeOperator.operator_id)}
                            className="inline-flex items-center gap-1 rounded border border-rose-200 bg-rose-50 px-2 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
                          >
                            <Trash2 className="h-3 w-3" /> Remove
                          </button>
                        ) : (
                          <span className="text-[11px] text-slate-400">{isSelf ? "Active" : "Locked"}</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
        )}

        <div className={`space-y-4 ${isAdmin ? "lg:col-span-5" : "lg:col-span-6"}`}>
          {isAdmin && (
          <form
            onSubmit={handleCreate}
            className="space-y-3 rounded-xl border border-stone-200 bg-white p-4 shadow-sm"
          >
            <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900">
              <UserPlus className="h-4 w-4 text-emerald-700" />
              Create New Account (OP / Lala / Admin)
            </h3>
            <p className="text-[11px] text-slate-500">
              Passwords are salted &amp; PBKDF2-SHA256 hashed in DynamoDB. OPs check customer flows; Lalas manage 1 assigned store.
            </p>
            {createErr && (
              <div className="rounded border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-[11px] font-medium text-rose-700">
                {createErr}
              </div>
            )}
            <input
              type="text"
              disabled={!isAdmin || busy}
              placeholder="Username (e.g. sara)"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-xs text-slate-900 disabled:bg-stone-100"
            />
            <input
              type="text"
              disabled={!isAdmin || busy}
              placeholder="Display Name (e.g. Sara — Night Shift)"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-xs text-slate-900 disabled:bg-stone-100"
            />
            <input
              type="password"
              disabled={!isAdmin || busy}
              placeholder="Password (min 4 chars)"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-xs text-slate-900 disabled:bg-stone-100"
            />
            <select
              disabled={!isAdmin || busy}
              value={role}
              onChange={(e) => setRole(e.target.value)}
              className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-xs text-slate-900 disabled:bg-stone-100"
            >
              <option value="Operator">Operator (Approvals, Dispatch, Vendors, Riders &amp; Audit)</option>
              <option value="Lala">Lala (Sub-Operator · Edit Inventory &amp; Batch for 1 Store)</option>
              <option value="Admin">Admin (Full Access + Account &amp; System Control)</option>
            </select>
            {role === "Lala" && (
              <div>
                <label className="mb-1 block text-[11px] font-semibold text-slate-700">
                  Assigned Vendor / Store (1 Store Only)
                </label>
                <select
                  disabled={!isAdmin || busy}
                  value={assignedVendorId}
                  onChange={(e) => setAssignedVendorId(e.target.value)}
                  className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-xs text-slate-900 disabled:bg-stone-100"
                >
                  {vendors.map((v) => (
                    <option key={v.vendor_id} value={v.vendor_id}>
                      {v.name}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <button
              type="submit"
              disabled={!isAdmin || busy}
              className="w-full rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-45"
            >
              {busy ? "Creating..." : "Create Account"}
            </button>
          </form>
          )}

          {activeOperator && (
            <form
              onSubmit={handlePasswordChange}
              className="space-y-3 rounded-xl border border-stone-200 bg-white p-4 shadow-sm"
            >
              <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900">
                <KeyRound className="h-4 w-4 text-sky-700" />
                Change My Password ({activeOperator.username || activeOperator.name})
              </h3>
              {pwError && (
                <div className="rounded border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-[11px] font-medium text-rose-700">
                  {pwError}
                </div>
              )}
              <input
                type="password"
                placeholder="Current password"
                value={currPw}
                onChange={(e) => setCurrPw(e.target.value)}
                className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-xs text-slate-900"
              />
              <input
                type="password"
                placeholder="New password (min 4 chars)"
                value={nextPw}
                onChange={(e) => setNextPw(e.target.value)}
                className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-xs text-slate-900"
              />
              <button
                type="submit"
                disabled={pwBusy || !currPw || nextPw.length < 4}
                className="w-full rounded-lg bg-sky-700 px-4 py-2 text-xs font-semibold text-white hover:bg-sky-800 disabled:opacity-45"
              >
                {pwBusy ? "Updating..." : "Update Password"}
              </button>
            </form>
          )}

          {isAdmin && (
            <div className="rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
              <div className="text-xs font-bold text-slate-900">Clean Presentation Reset</div>
              <p className="mt-1 text-[11px] text-slate-500">
                Resets orders, holds, batches, and feedback to a completely clean empty queue for live demos (keeps menus, zones &amp; accounts).
              </p>
              <button
                type="button"
                onClick={onResetDemo}
                className="mt-3 rounded-lg border border-rose-300 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100"
              >
                Reset Synthetic Demo Data
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
