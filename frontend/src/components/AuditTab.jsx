import React from "react";
import { Activity, Cloud, Lock } from "lucide-react";

export default function AuditTab({ audit, awsInfo }) {
  return (
    <div className="grid gap-6 lg:grid-cols-12">
      <div className="lg:col-span-8">
        <h2 className="mb-3 flex items-center gap-2 text-base font-bold text-slate-900">
          <Activity className="h-4 w-4 text-emerald-700" />
          Operations Audit Log (Approvals, Auto-Replies, Holds &amp; S3 Dispatches)
        </h2>
        <div className="overflow-x-auto rounded-xl border border-stone-200 bg-white shadow-sm">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-stone-200 bg-stone-50 text-slate-600">
              <tr>
                <th className="px-3 py-2.5">Time</th>
                <th className="px-3 py-2.5">Actor</th>
                <th className="px-3 py-2.5">Action</th>
                <th className="px-3 py-2.5">Target</th>
                <th className="px-3 py-2.5">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-100 text-slate-800">
              {audit.map((evt) => (
                <tr key={evt.event_id} className="hover:bg-stone-50">
                  <td className="px-3 py-2 font-mono text-[11px] text-slate-500">
                    {new Date(evt.timestamp).toLocaleTimeString()}
                  </td>
                  <td className="px-3 py-2 font-semibold text-emerald-800">{evt.actor}</td>
                  <td className="px-3 py-2 font-mono text-[11px]">{evt.action}</td>
                  <td className="px-3 py-2 font-mono text-[11px] text-sky-700">{evt.target_id}</td>
                  <td className="px-3 py-2 text-[11px] text-slate-600">
                    {JSON.stringify(evt.details)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="space-y-4 lg:col-span-4">
        <div className="rounded-xl border border-stone-200 bg-white p-4 text-xs shadow-sm">
          <h3 className="mb-2 flex items-center gap-2 text-sm font-bold text-slate-900">
            <Cloud className="h-4 w-4 text-sky-700" />
            Cloud Infrastructure ({awsInfo?.region})
          </h3>
          <ul className="space-y-2 text-slate-700">
            <li>
              <strong>Amazon Bedrock LLM:</strong>{" "}
              <code className="text-emerald-800">{awsInfo?.bedrock_model}</code>
            </li>
            <li>
              <strong>Bedrock Policy Embeddings:</strong>{" "}
              <code className="text-sky-800">{awsInfo?.embed_model}</code>
            </li>
            <li>
              <strong>Amazon DynamoDB:</strong> 8 tables (<code>karobar_*</code>) with conditional atomic stock holds &amp; feedback
            </li>
            <li>
              <strong>Amazon S3:</strong>{" "}
              <code className="text-amber-800">{awsInfo?.s3_bucket}</code> (dispatched rider manifests + JSON)
            </li>
            <li>
              <strong>Routing Engine:</strong> OpenStreetMap + OSRM multi-stop GIKI/Topi road routing
            </li>
          </ul>
        </div>

        <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-xs text-emerald-950">
          <div className="mb-1 flex items-center gap-1.5 font-bold text-emerald-900">
            <Lock className="h-4 w-4 text-emerald-700" />
            Responsible Operations Rules
          </div>
          <ul className="list-disc space-y-1 pl-4 text-[11px] text-emerald-900">
            <li>Low-risk menu/FAQ queries auto-reply directly without interrupting the Operator.</li>
            <li>All stock reservations, price receipts, rejections, and dispatches require Operator approval.</li>
            <li>Phone numbers remain masked by default; explicit reveal-for-call actions are audited.</li>
          </ul>
        </div>
      </div>
    </div>
  );
}
