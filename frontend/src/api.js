async function request(path, options = {}) {
  let opHeaders = {};
  try {
    const rawOp = localStorage.getItem("karobar_desk_operator_v2");
    if (rawOp) {
      const op = JSON.parse(rawOp);
      if (op?.operator_id) opHeaders = { "X-Operator-Id": op.operator_id };
    }
  } catch {
    // ignore localStorage read errors
  }
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...opHeaders, ...(options.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      msg = data.detail || data.error || msg;
    } catch {
      // ignore json parse error
    }
    throw new Error(msg);
  }
  return res.json();
}

export const api = {
  getState: () => request("/api/state"),
  resetDemo: () => request("/api/demo/reset", { method: "POST" }),
  loginOperator: (payload) =>
    request("/api/operators/login", { method: "POST", body: JSON.stringify(payload) }),
  createOperator: (payload) =>
    request("/api/operators", { method: "POST", body: JSON.stringify(payload) }),
  deleteOperator: (operatorId, adminOperatorId) =>
    request(`/api/operators/${operatorId}?admin_operator_id=${encodeURIComponent(adminOperatorId)}`, {
      method: "DELETE",
    }),
  changePassword: (operatorId, payload) =>
    request(`/api/operators/${operatorId}/password`, { method: "POST", body: JSON.stringify(payload) }),
  heartbeatOperator: (operatorId) =>
    request(`/api/operators/${operatorId}/heartbeat`, { method: "POST" }),
  claimOrder: (orderId, payload) =>
    request(`/api/orders/${orderId}/claim`, { method: "POST", body: JSON.stringify(payload) }),
  sendSimulatedMessage: (payload) =>
    request("/api/messages/incoming", { method: "POST", body: JSON.stringify(payload) }),
  approveOrder: (orderId, payload) =>
    request(`/api/orders/${orderId}/approve`, { method: "POST", body: JSON.stringify(payload) }),
  polishDecline: (orderId, payload) =>
    request(`/api/orders/${orderId}/polish-decline`, { method: "POST", body: JSON.stringify(payload) }),
  rejectOrder: (orderId, payload) =>
    request(`/api/orders/${orderId}/reject`, { method: "POST", body: JSON.stringify(payload) }),
  expireOrderNow: (orderId) =>
    request(`/api/orders/${orderId}/expire-now`, { method: "POST" }),
  revealCustomer: (customerKey) => request(`/api/customers/${customerKey}/reveal`),
  notifyCustomer: (customerKey, message, operatorName = null) =>
    request(`/api/customers/${customerKey}/notify`, {
      method: "POST",
      body: JSON.stringify({ message, operator_name: operatorName }),
    }),
  createVendor: (payload) =>
    request("/api/vendors", { method: "POST", body: JSON.stringify(payload) }),
  createItem: (payload) =>
    request("/api/items", { method: "POST", body: JSON.stringify(payload) }),
  adjustItem: (itemId, payload) =>
    request(`/api/items/${itemId}`, { method: "PATCH", body: JSON.stringify(payload) }),
  deleteItem: (itemId) =>
    request(`/api/items/${itemId}`, { method: "DELETE" }),
  listFeedback: () => request("/api/feedback"),
  createFeedback: (payload) =>
    request("/api/feedback", { method: "POST", body: JSON.stringify(payload) }),
  markFeedbackReviewed: (feedbackId) =>
    request(`/api/feedback/${feedbackId}/reviewed`, { method: "POST" }),
  createPolicy: (payload) =>
    request("/api/policies", { method: "POST", body: JSON.stringify(payload) }),
  deletePolicy: (policyId) =>
    request(`/api/policies/${policyId}`, { method: "DELETE" }),
  testRag: (q, includeInternal = false) =>
    request(`/api/rag/test?q=${encodeURIComponent(q)}&include_internal=${includeInternal}`),
  createZone: (payload) =>
    request("/api/zones", { method: "POST", body: JSON.stringify(payload) }),
  dispatchBatch: (batchId, payload) =>
    request(`/api/batches/dispatch?batch_id=${encodeURIComponent(batchId)}`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  markStopDelivered: (batchId, orderId) =>
    request(`/api/batches/${batchId}/stops/${orderId}/deliver`, { method: "POST" }),
  getWhatsappStatus: () => request("/api/whatsapp/status"),
  requestWhatsappPairCode: (phoneNumber) =>
    request("/api/whatsapp/pair-code", {
      method: "POST",
      body: JSON.stringify({ phone_number: phoneNumber }),
    }),
};
