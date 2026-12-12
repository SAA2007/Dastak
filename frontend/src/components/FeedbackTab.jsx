import React, { useState } from "react";
import { CheckCircle2, MessageSquareHeart, Plus, Star } from "lucide-react";

export default function FeedbackTab({
  feedback = [],
  vendors = [],
  canManageFeedback = true,
  onCreateFeedback,
  onMarkReviewed,
}) {
  const [vendorName, setVendorName] = useState("General");
  const [category, setCategory] = useState("Service");
  const [rating, setRating] = useState(5);
  const [customerAlias, setCustomerAlias] = useState("Student Feedback");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!message.trim()) return;
    setBusy(true);
    try {
      await onCreateFeedback({
        customer_key: "OP-LOGGED",
        customer_alias: customerAlias.trim() || "Student Feedback",
        vendor_name: vendorName,
        category,
        rating: Number(rating),
        message: message.trim(),
      });
      setMessage("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-6 lg:grid-cols-12">
      <div className={`space-y-3 ${canManageFeedback ? "lg:col-span-8" : "lg:col-span-12"}`}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-base font-bold text-slate-900">
            <MessageSquareHeart className="h-4 w-4 text-emerald-700" />
            Customer Feedback &amp; Reviews ({feedback.length})
          </h2>
          <span className="text-xs text-slate-500">
            {canManageFeedback
              ? "Saved automatically when students send feedback/ratings on WhatsApp or logged by Operators"
              : "Read-only customer reviews for your store"}
          </span>
        </div>

        {feedback.length === 0 ? (
          <div className="rounded-xl border border-dashed border-stone-300 bg-white p-8 text-center text-xs text-slate-500">
            No customer feedback recorded yet. Students can send reviews/complaints on WhatsApp, or log one on the right.
          </div>
        ) : (
          <div className="space-y-3">
            {feedback.map((fb) => (
              <div key={fb.feedback_id} className="rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-bold text-slate-900">{fb.feedback_id}</span>
                      <span className="rounded-full border border-stone-200 bg-stone-50 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                        {fb.category}
                      </span>
                      <span className="rounded-full bg-sky-50 px-2 py-0.5 text-[11px] font-medium text-sky-800">
                        {fb.vendor_name}
                      </span>
                      {fb.rating != null && (
                        <span className="inline-flex items-center gap-0.5 rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-bold text-amber-800">
                          <Star className="h-3 w-3 fill-amber-500 text-amber-500" /> {fb.rating}/5
                        </span>
                      )}
                    </div>
                    <div className="mt-1 text-xs text-slate-500">
                      From <strong className="text-slate-800">{fb.customer_alias}</strong>{" "}
                      {fb.customer_phone_masked ? `(${fb.customer_phone_masked})` : ""} ·{" "}
                      {new Date(fb.created_at).toLocaleString()}
                    </div>
                  </div>

                  {fb.status === "REVIEWED" ? (
                    <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700">
                      <CheckCircle2 className="h-3 w-3" /> Reviewed
                    </span>
                  ) : canManageFeedback ? (
                    <button
                      type="button"
                      onClick={() => onMarkReviewed(fb.feedback_id)}
                      className="rounded-lg border border-emerald-300 bg-emerald-50 px-2.5 py-1 text-[11px] font-semibold text-emerald-800 hover:bg-emerald-100"
                    >
                      Mark Reviewed
                    </button>
                  ) : (
                    <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-[11px] font-semibold text-amber-800">
                      New Review
                    </span>
                  )}
                </div>

                <p className="mt-2.5 rounded-lg border border-stone-100 bg-stone-50 p-2.5 text-xs text-slate-800">
                  "{fb.message}"
                </p>
              </div>
            ))}
          </div>
        )}
      </div>

      {canManageFeedback && (
      <form
        onSubmit={handleSubmit}
        className="h-fit space-y-3 rounded-xl border border-stone-200 bg-white p-4 shadow-sm lg:col-span-4"
      >
        <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900">
          <Plus className="h-4 w-4 text-emerald-700" />
          Log Customer Feedback
        </h3>
        <input
          type="text"
          placeholder="Customer / Hostel Label"
          value={customerAlias}
          onChange={(e) => setCustomerAlias(e.target.value)}
          className="w-full rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs text-slate-900"
        />
        <select
          value={vendorName}
          onChange={(e) => setVendorName(e.target.value)}
          className="w-full rounded-lg border border-stone-300 bg-white px-3 py-1.5 text-xs text-slate-900"
        >
          <option value="General">General / Platform</option>
          {vendors.map((v) => (
            <option key={v.vendor_id} value={v.name}>
              {v.name}
            </option>
          ))}
        </select>
        <div className="grid grid-cols-2 gap-2">
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
          >
            <option value="Service">Service</option>
            <option value="Food Quality">Food Quality</option>
            <option value="Delivery">Delivery</option>
            <option value="App/Bot">App/Bot</option>
            <option value="Other">Other</option>
          </select>
          <select
            value={rating}
            onChange={(e) => setRating(e.target.value)}
            className="rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
          >
            {[5, 4, 3, 2, 1].map((n) => (
              <option key={n} value={n}>
                {n} / 5 Stars
              </option>
            ))}
          </select>
        </div>
        <textarea
          rows={3}
          placeholder="Feedback or complaint details..."
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          className="w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-xs text-slate-900"
        />
        <button
          type="submit"
          disabled={busy || !message.trim()}
          className="w-full rounded-lg bg-emerald-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-45"
        >
          {busy ? "Saving..." : "Save Feedback"}
        </button>
      </form>
      )}
    </div>
  );
}
