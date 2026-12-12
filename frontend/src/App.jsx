import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Bike,
  CheckSquare,
  Database,
  FileText,
  KeyRound,
  LogOut,
  MessageSquareHeart,
  MessageSquarePlus,
  Moon,
  QrCode,
  RefreshCw,
  RotateCcw,
  Shield,
  Sun,
  Truck,
  UserCheck,
  Users,
} from "lucide-react";
import { api } from "./api.js";
import ApprovalsTab from "./components/ApprovalsTab.jsx";
import BatchingTab from "./components/BatchingTab.jsx";
import CustomersTab from "./components/CustomersTab.jsx";
import RidersTab from "./components/RidersTab.jsx";
import InventoryRagTab from "./components/InventoryRagTab.jsx";
import AuditTab from "./components/AuditTab.jsx";
import FeedbackTab from "./components/FeedbackTab.jsx";
import AdminTab from "./components/AdminTab.jsx";
import SimulatorModal from "./components/SimulatorModal.jsx";
import QrModal from "./components/QrModal.jsx";
import OperatorModal from "./components/OperatorModal.jsx";

const CACHE_KEY = "karobar_desk_state_v2";
const OP_KEY = "karobar_desk_operator_v2";
const THEME_KEY = "karobar_desk_theme_v1";

function loadCachedState() {
  try {
    const raw = localStorage.getItem(CACHE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function loadSavedOperator() {
  try {
    const raw = localStorage.getItem(OP_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export default function App() {
  const [state, setState] = useState(loadCachedState);
  const [activeOperator, setActiveOperator] = useState(loadSavedOperator);
  const [tab, setTab] = useState("approvals");
  const [syncing, setSyncing] = useState(true);
  const [toast, setToast] = useState(null);
  const [simOpen, setSimOpen] = useState(false);
  const [qrOpen, setQrOpen] = useState(false);
  const [opOpen, setOpOpen] = useState(() => !loadSavedOperator());
  const [darkMode, setDarkMode] = useState(() => {
    try {
      return localStorage.getItem(THEME_KEY) === "dark";
    } catch {
      return false;
    }
  });

  useEffect(() => {
    document.documentElement.classList.toggle("dark", darkMode);
    try {
      localStorage.setItem(THEME_KEY, darkMode ? "dark" : "light");
    } catch {
      // ignore
    }
  }, [darkMode]);

  const notify = (msg, type = "ok") => {
    setToast({ msg, type });
    setTimeout(() => setToast(null), 4000);
  };

  const loadState = useCallback(async () => {
    setSyncing(true);
    try {
      const data = await api.getState();
      setState(data);
      setActiveOperator((prev) => {
        if (!prev) return null;
        const stillExists = (data.operators || []).find((op) => op.operator_id === prev.operator_id);
        if (!stillExists) {
          localStorage.removeItem(OP_KEY);
          setOpOpen(true);
          return null;
        }
        return stillExists;
      });
      try {
        localStorage.setItem(CACHE_KEY, JSON.stringify(data));
      } catch {
        // ignore
      }
    } catch (err) {
      notify(err.message || "Backend unreachable", "err");
    } finally {
      setSyncing(false);
    }
  }, []);

  useEffect(() => {
    loadState();
    const id = setInterval(loadState, 4000);
    return () => clearInterval(id);
  }, [loadState]);

  useEffect(() => {
    if (!activeOperator?.operator_id) return;
    const hb = setInterval(() => {
      api.heartbeatOperator(activeOperator.operator_id).catch(() => {});
    }, 30000);
    return () => clearInterval(hb);
  }, [activeOperator?.operator_id]);

  const handleOperatorLogin = async (payload) => {
    const res = await api.loginOperator(payload);
    setActiveOperator(res.operator);
    localStorage.setItem(OP_KEY, JSON.stringify(res.operator));
    setTab((res.operator?.role || "").toLowerCase() === "lala" ? "inventory" : "approvals");
    await loadState();
    notify(`Signed in as ${res.operator.name}`, "ok");
  };

  const handleOperatorLogout = () => {
    setActiveOperator(null);
    localStorage.removeItem(OP_KEY);
    setOpOpen(true);
    notify("Signed out.", "ok");
  };

  const wrap = async (fn, successMsg) => {
    try {
      const res = await fn();
      await loadState();
      if (successMsg) notify(typeof successMsg === "function" ? successMsg(res) : successMsg, "ok");
      return res;
    } catch (err) {
      notify(err.message || "Operation failed", "err");
      throw err;
    }
  };

  const stats = state?.stats || {};
  const wa = state?.whatsapp || {};
  const opRole = (activeOperator?.role || "").toLowerCase();
  const isAdmin = opRole === "admin";
  const isLala = opRole === "lala";
  const lalaVendorId = isLala ? activeOperator?.assigned_vendor_id : null;
  const lalaVendorName = isLala ? activeOperator?.assigned_vendor_name : null;

  const scopedOrders = isLala
    ? (state?.orders || []).filter((o) => o.vendor_id === lalaVendorId)
    : state?.orders || [];
  const scopedProposedBatches = isLala
    ? (state?.proposed_batches || []).filter((b) => b.vendor_id === lalaVendorId)
    : state?.proposed_batches || [];
  const scopedDispatchedBatches = isLala
    ? (state?.dispatched_batches || []).filter((b) => b.vendor_id === lalaVendorId)
    : state?.dispatched_batches || [];
  const scopedItems = isLala
    ? (state?.items || []).filter((i) => i.vendor_id === lalaVendorId)
    : state?.items || [];
  const scopedFeedback = isLala
    ? (state?.feedback || []).filter((f) => f.vendor_name === lalaVendorName)
    : state?.feedback || [];
  const scopedPendingCount = isLala
    ? scopedOrders.filter((o) => o.status === "PENDING_APPROVAL" || o.status === "NEEDS_INFO").length
    : stats.pending_approvals ?? 0;
  const scopedHeldUnits = isLala
    ? scopedItems.reduce((acc, i) => acc + (i.stock_reserved || 0), 0)
    : stats.active_held_units ?? 0;
  const scopedReadyCount = isLala
    ? scopedOrders.filter((o) => o.status === "APPROVED").length
    : stats.approved_awaiting_batch ?? 0;
  const scopedPlatformFee = isAdmin ? stats.total_platform_fee_pkr ?? 0 : 0;
  const scopedStoreRevenue = isLala
    ? scopedOrders
        .filter((o) => ["APPROVED", "BATCHED", "DISPATCHED", "DELIVERED"].includes(o.status))
        .reduce((acc, o) => acc + (o.subtotal_pkr || 0), 0)
    : 0;
  const scopedTripsEliminated = isLala
    ? [...scopedProposedBatches, ...scopedDispatchedBatches].reduce(
        (acc, b) => acc + Math.max(0, (b.order_ids?.length || 0) - 1),
        0
      )
    : stats.trips_eliminated ?? 0;

  useEffect(() => {
    if (isLala && !["inventory", "batching", "feedback", "admin"].includes(tab)) {
      setTab("inventory");
    }
  }, [isLala, tab]);

  return (
    <div className="min-h-screen bg-stone-50 text-slate-900">
      {/* Persistent Privacy & Demo Data Compliance Banner */}
      <div className="border-b border-amber-200 bg-amber-50 px-3 py-1.5 text-center text-[11px] font-medium text-amber-900 sm:px-4 sm:text-xs">
        <span className="inline-flex flex-wrap items-center justify-center gap-1.5">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-600" />
          PRIVACY &amp; DEMO NOTICE · Customer phones &amp; IDs masked (no raw PII exposed) · Placeholder &amp; live campus data · Region:{" "}
          <strong>{state?.aws_info?.region || "ap-southeast-2"}</strong>
        </span>
      </div>

      {/* Header */}
      <header className="border-b border-stone-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div>
            <div className="flex items-center gap-2.5">
              <span className="rounded-lg bg-emerald-700 px-2.5 py-0.5 text-xs font-bold text-white">
                Karobar Desk
              </span>
              <h1 className="text-base font-bold text-slate-900 sm:text-lg">
                GIKI &amp; Multi-Store Order &amp; Dispatch Console
              </h1>
              {syncing && <span className="text-[11px] font-medium text-slate-400">Syncing...</span>}
            </div>
            <p className="text-xs text-slate-500">
              Independent Tuc &amp; Campus Stores · Multi-Operator Routing · GIKI Road Batching · AWS DynamoDB &amp; S3
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setOpOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-900 hover:bg-emerald-100"
            >
              <UserCheck className="h-3.5 w-3.5 text-emerald-700" />
              {activeOperator
                ? `${activeOperator.name}${isLala && lalaVendorName ? ` · ${lalaVendorName}` : ""}`
                : "Operator Sign-In"}
            </button>
            {activeOperator && (
              <>
                <button
                  type="button"
                  onClick={() => setTab("admin")}
                  title="Change Password & Account Settings"
                  className="inline-flex items-center gap-1 rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-stone-100"
                >
                  <KeyRound className="h-3.5 w-3.5 text-sky-600" />
                  Pw
                </button>
                <button
                  type="button"
                  onClick={handleOperatorLogout}
                  title="Sign Out"
                  className="rounded-lg border border-stone-300 bg-white p-1.5 text-slate-600 hover:bg-rose-50 hover:text-rose-700"
                >
                  <LogOut className="h-4 w-4" />
                </button>
              </>
            )}

            <button
              type="button"
              onClick={() => (isLala ? notify("WhatsApp Bridge is managed by Operator / Admin.") : setQrOpen(true))}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold ${
                wa.connected
                  ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                  : "border-amber-200 bg-amber-50 text-amber-800"
              }`}
            >
              <QrCode className="h-3.5 w-3.5" />
              {wa.connected ? `WA Connected (${wa.phone_masked})` : `WhatsApp: ${wa.state || "Offline"}`}
            </button>

            {!isLala && (
              <button
                type="button"
                onClick={() => setSimOpen(true)}
                className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
              >
                <MessageSquarePlus className="h-3.5 w-3.5" />
                Test Msg
              </button>
            )}

            <button
              type="button"
              onClick={() => setDarkMode((v) => !v)}
              title={darkMode ? "Switch to Light Theme" : "Switch to Dark Theme"}
              className="inline-flex items-center gap-1 rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-stone-100"
            >
              {darkMode ? <Sun className="h-3.5 w-3.5 text-amber-400" /> : <Moon className="h-3.5 w-3.5 text-slate-600" />}
              {darkMode ? "Light" : "Dark"}
            </button>

            <button
              type="button"
              onClick={loadState}
              className="rounded-lg border border-stone-300 bg-white p-1.5 text-slate-600 hover:bg-stone-100"
              title="Refresh"
            >
              <RefreshCw className="h-4 w-4" />
            </button>

            {isAdmin && (
              <button
                type="button"
                onClick={() => wrap(() => api.resetDemo(), "Synthetic demo data reset.")}
                className="inline-flex items-center gap-1 rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-stone-100"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Reset Demo
              </button>
            )}
          </div>
        </div>
      </header>

      {/* Toast */}
      {toast && (
        <div
          className={`fixed bottom-4 right-4 z-50 rounded-xl border px-4 py-2.5 text-xs font-semibold shadow-lg ${
            toast.type === "err"
              ? "border-rose-200 bg-rose-50 text-rose-800"
              : "border-emerald-200 bg-emerald-50 text-emerald-900"
          }`}
        >
          {toast.msg}
        </div>
      )}

      <main className="mx-auto max-w-7xl px-4 py-5">
        {/* KPI Strip (Role-Scoped Financial Visibility) */}
        <div className="mb-5 grid grid-cols-2 gap-3 sm:grid-cols-5">
          <div className="rounded-xl border border-stone-200 bg-white p-3 shadow-sm">
            <div className="text-[11px] font-medium text-slate-500">
              {isLala ? "Store Items Listed" : "Order Approvals"}
            </div>
            <div className="mt-1 text-2xl font-bold text-amber-700">
              {isLala ? scopedItems.length : scopedPendingCount}
            </div>
          </div>
          <div className="rounded-xl border border-stone-200 bg-white p-3 shadow-sm">
            <div className="text-[11px] font-medium text-slate-500">Units on Temp Hold</div>
            <div className="mt-1 text-2xl font-bold text-rose-700">{scopedHeldUnits}</div>
          </div>
          <div className="rounded-xl border border-stone-200 bg-white p-3 shadow-sm">
            <div className="text-[11px] font-medium text-slate-500">
              {isLala ? "Ready to Batch" : "Ready for Dispatch"}
            </div>
            <div className="mt-1 text-2xl font-bold text-sky-700">{scopedReadyCount}</div>
          </div>
          {isAdmin ? (
            <div className="rounded-xl border border-stone-200 bg-white p-3 shadow-sm">
              <div className="text-[11px] font-medium text-slate-500">Platform Fee Earned (All)</div>
              <div className="mt-1 text-2xl font-bold text-emerald-700">Rs. {scopedPlatformFee}</div>
            </div>
          ) : isLala ? (
            <div className="rounded-xl border border-stone-200 bg-white p-3 shadow-sm">
              <div className="text-[11px] font-medium text-slate-500">Store Revenue Earned</div>
              <div className="mt-1 text-2xl font-bold text-emerald-700">Rs. {scopedStoreRevenue}</div>
            </div>
          ) : (
            <div className="rounded-xl border border-stone-200 bg-white p-3 shadow-sm">
              <div className="text-[11px] font-medium text-slate-500">Active Rider Tasks</div>
              <div className="mt-1 text-2xl font-bold text-emerald-700">{stats.active_rider_tasks ?? 0}</div>
            </div>
          )}
          <div className="rounded-xl border border-stone-200 bg-white p-3 shadow-sm">
            <div className="text-[11px] font-medium text-slate-500">
              {isLala ? "Store Batches Ready" : "Trips Eliminated"}
            </div>
            <div className="mt-1 text-2xl font-bold text-slate-900">
              {isLala ? scopedProposedBatches.length : scopedTripsEliminated}
            </div>
          </div>
        </div>

        {/* Navigation Tabs */}
        <div className="mb-5 flex flex-nowrap gap-2 overflow-x-auto border-b border-stone-200 pb-3 sm:flex-wrap">
          {[
            ...(!isLala
              ? [{ id: "approvals", label: `Order Approvals (${scopedPendingCount})`, icon: CheckSquare }]
              : []),
            ...(isLala
              ? [{ id: "inventory", label: "My Store Inventory", icon: Database }]
              : []),
            {
              id: "batching",
              label: isLala
                ? `Store Batching & Map (${scopedProposedBatches.length})`
                : `Delivery Batching & Map (${scopedProposedBatches.length})`,
              icon: Truck,
            },
            ...(!isLala
              ? [
                  {
                    id: "riders",
                    label: `Riders & Tasks (${stats.active_rider_tasks ?? 0})`,
                    icon: Bike,
                  },
                  {
                    id: "customers",
                    label: `Customers & Moderation (${state?.customers?.length ?? 0})`,
                    icon: Users,
                  },
                ]
              : []),
            {
              id: "feedback",
              label: isLala ? `Store Reviews (${scopedFeedback.length})` : `Feedback (${scopedFeedback.length})`,
              icon: MessageSquareHeart,
            },
            ...(!isLala
              ? [{ id: "inventory", label: isAdmin ? "Inventory, Vendors & Rules" : "Vendors & Shop Rules", icon: Database }]
              : []),
            { id: "admin", label: isAdmin ? "Admin & Password" : "Account & Password", icon: Shield },
            ...(!isLala ? [{ id: "audit", label: "Audit & Cloud Stack", icon: FileText }] : []),
          ].map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
                tab === id
                  ? "bg-emerald-700 text-white shadow-sm"
                  : "border border-stone-300 bg-white text-slate-700 hover:bg-stone-100"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {label}
            </button>
          ))}
        </div>

        {!state ? (
          <div className="rounded-xl border border-stone-200 bg-white py-20 text-center text-sm text-slate-500">
            Connecting to Karobar Desk backend...
          </div>
        ) : tab === "approvals" ? (
          <ApprovalsTab
            orders={scopedOrders}
            zones={state.zones}
            activeOperator={activeOperator}
            onApprove={(id, payload) =>
              wrap(
                () => api.approveOrder(id, payload),
                (res) =>
                  res?.whatsapp_delivery?.sent
                    ? `Order ${id} approved & receipt sent on WhatsApp!`
                    : `Order ${id} approved! (${res?.whatsapp_delivery?.mode || "Simulator / WhatsApp not sent"})`
              )
            }
            onReject={(id, payload) =>
              wrap(() => api.rejectOrder(id, payload), `Order ${id} declined & held stock released!`)
            }
            onPolishDecline={async (id, payload) => {
              try {
                const res = await api.polishDecline(id, payload);
                notify("AI polished decline draft — review and edit before sending.");
                return res;
              } catch (err) {
                notify(err.message || "Could not polish decline draft", "err");
                return null;
              }
            }}
            onExpireNow={(id) =>
              wrap(() => api.expireOrderNow(id), `Hold expired for ${id}; stock returned to available.`)
            }
            onClaim={(id, payload) =>
              wrap(() => api.claimOrder(id, payload), `Claimed order ${id} to ${payload.operator_name}.`)
            }
            onNotifyCustomer={(key, msg) =>
              wrap(() => api.notifyCustomer(key, msg, activeOperator?.name), "Custom WhatsApp message sent & logged!")
            }
          />
        ) : tab === "batching" ? (
          <BatchingTab
            zones={state.zones}
            vendors={state.vendors}
            proposedBatches={scopedProposedBatches}
            dispatchedBatches={scopedDispatchedBatches}
            viewerRole={isAdmin ? "admin" : isLala ? "lala" : "operator"}
            canAddZone={!isLala}
            onDispatch={(batchId, payload) =>
              wrap(
                () => api.dispatchBatch(batchId, payload),
                `Batch ${batchId} dispatched & manifest uploaded to Amazon S3!`
              )
            }
            onAddZone={(payload) =>
              wrap(() => api.createZone(payload), `Added zone: ${payload.name}`)
            }
          />
        ) : tab === "riders" ? (
          <RidersTab
            batches={state.dispatched_batches || []}
            onMarkStopDelivered={(batchId, orderId) =>
              wrap(() => api.markStopDelivered(batchId, orderId), `Order ${orderId} marked Delivered!`)
            }
            onPingCustomer={(key, msg) =>
              wrap(() => api.notifyCustomer(key, msg, activeOperator?.name || "Rider"), "Rider arrival ping sent & logged!")
            }
          />
        ) : tab === "customers" ? (
          <CustomersTab
            customers={state.customers || []}
            showMoney={isAdmin}
            onRevealContact={(key) => api.revealCustomer(key)}
            onNotifyCustomer={(key, msg) =>
              wrap(() => api.notifyCustomer(key, msg, activeOperator?.name), "WhatsApp message sent & logged!")
            }
          />
        ) : tab === "feedback" ? (
          <FeedbackTab
            feedback={scopedFeedback}
            vendors={isLala ? (state.vendors || []).filter((v) => v.vendor_id === lalaVendorId) : state.vendors || []}
            canManageFeedback={!isLala}
            onCreateFeedback={(payload) =>
              wrap(() => api.createFeedback(payload), "Feedback recorded to DynamoDB!")
            }
            onMarkReviewed={(fid) =>
              wrap(() => api.markFeedbackReviewed(fid), `Feedback ${fid} marked Reviewed.`)
            }
          />
        ) : tab === "inventory" ? (
          <InventoryRagTab
            items={scopedItems}
            vendors={state.vendors}
            zones={state.zones}
            policies={state.policies}
            activeOperator={activeOperator}
            onRestock={(id, payload) =>
              wrap(() => api.adjustItem(id, payload), "Inventory updated in DynamoDB.")
            }
            onAddItem={(payload) =>
              wrap(() => api.createItem(payload), `Added ${payload.name} to DynamoDB.`)
            }
            onDeleteItem={(id) =>
              wrap(() => api.deleteItem(id), "Item deleted from DynamoDB.")
            }
            onAddVendor={(payload) =>
              wrap(() => api.createVendor(payload), `Added store "${payload.name}" to DynamoDB.`)
            }
            onAddPolicy={(payload) =>
              wrap(() => api.createPolicy(payload), `Saved policy "${payload.title}".`)
            }
            onDeletePolicy={(id) =>
              wrap(() => api.deletePolicy(id), "Policy removed.")
            }
            onTestRag={(q) => api.testRag(q)}
          />
        ) : tab === "admin" ? (
          <AdminTab
            operators={state.operators || []}
            vendors={state.vendors || []}
            activeOperator={activeOperator}
            onCreateOperator={(payload) =>
              wrap(() => api.createOperator(payload), `Created account @${payload.username}!`)
            }
            onDeleteOperator={(opId, adminId) =>
              wrap(() => api.deleteOperator(opId, adminId), "Operator account removed.")
            }
            onChangePassword={(opId, payload) =>
              wrap(() => api.changePassword(opId, payload), "Password updated successfully!")
            }
            onSwitchAccount={() => setOpOpen(true)}
            onResetDemo={() => wrap(() => api.resetDemo(), "Reset complete — clean empty queue ready for live presentation.")}
          />
        ) : (
          <AuditTab audit={state.audit} awsInfo={state.aws_info} />
        )}
      </main>

      <SimulatorModal
        open={simOpen}
        onClose={() => setSimOpen(false)}
        onSend={(payload) =>
          wrap(
            () => api.sendSimulatedMessage(payload),
            (res) =>
              res.auto_replied
                ? "Auto-replied directly without Operator approval!"
                : "Order parsed & assigned with temporary stock hold!"
          )
        }
      />

      <QrModal open={qrOpen} onClose={() => setQrOpen(false)} whatsapp={wa} onRefresh={loadState} />

      <OperatorModal
        open={opOpen || !activeOperator}
        required={!activeOperator}
        onClose={() => setOpOpen(false)}
        operators={state?.operators || []}
        activeOperator={activeOperator}
        onLogin={handleOperatorLogin}
        onLogout={handleOperatorLogout}
      />
    </div>
  );
}
