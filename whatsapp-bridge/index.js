const express = require("express");
const fs = require("fs");
const path = require("path");
const qrcodeTerminal = require("qrcode-terminal");
const QRCode = require("qrcode");
const { Client, LocalAuth } = require("whatsapp-web.js");

const PORT = Number(process.env.WA_BRIDGE_PORT || 3001);
const BACKEND_URL = process.env.BACKEND_URL || "http://127.0.0.1:8000";

function findChromePath() {
  const candidates = [
    process.env.CHROME_PATH,
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
    "C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe",
    "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
    "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe",
  ].filter(Boolean);
  return candidates.find((p) => fs.existsSync(p));
}

const chromePath = findChromePath();
const puppeteerOpts = {
  headless: "new",
  args: [
    "--no-sandbox",
    "--disable-setuid-sandbox",
    "--disable-dev-shm-usage",
    "--disable-gpu",
    "--disable-blink-features=AutomationControlled",
    "--window-size=1280,800",
  ],
};
if (chromePath) {
  puppeteerOpts.executablePath = chromePath;
}

let state = "INITIALIZING";
let connected = false;
let latestQrDataUrl = null;
let latestPairingCode = null;
let connectedAlias = null;
let keepaliveTimer = null;

const client = new Client({
  authStrategy: new LocalAuth({
    dataPath: path.join(__dirname, ".wwebjs_auth"),
  }),
  puppeteer: puppeteerOpts,
  // Let Chromium report its genuine native User-Agent & platform (prevents OS/UA mismatch logouts)
  userAgent: false,
  deviceName: "Karobar Desk (AWS)",
  browserName: "Chrome",
  bypassCSP: true,
  takeoverOnConflict: true,
  takeoverTimeoutMs: 10000,
  authTimeoutMs: 60000,
});

client.on("qr", async (qr) => {
  state = "WAITING_FOR_QR_SCAN";
  connected = false;
  latestPairingCode = null;
  console.log("\n=== SCAN THIS QR WITH YOUR EXTRA WHATSAPP NUMBER ===");
  qrcodeTerminal.generate(qr, { small: true });
  try {
    latestQrDataUrl = await QRCode.toDataURL(qr);
  } catch (err) {
    console.error("[WA] QR image gen error:", err.message);
  }
});

client.on("code", (code) => {
  latestPairingCode = code;
  state = "WAITING_FOR_PAIRING_CODE";
  console.log("[WA] Pairing code:", code);
});

client.on("loading_screen", (percent, message) => {
  state = `SYNCING (${percent}%)`;
  latestQrDataUrl = null;
  console.log(`[WA LOADING] ${percent}% - ${message}`);
});

client.on("change_state", (waState) => {
  console.log("[WA STATE]", waState);
  if (waState === "CONNECTED") {
    connected = true;
    state = "CONNECTED";
  }
});

client.on("authenticated", () => {
  state = "AUTHENTICATED (Syncing...)";
  latestQrDataUrl = null;
  latestPairingCode = null;
  console.log("[WA] Authenticated.");
});

client.on("ready", async () => {
  state = "CONNECTED";
  connected = true;
  latestQrDataUrl = null;
  latestPairingCode = null;
  let wid = client.info?.wid?.user || "";
  try {
    const serialized = client.info?.wid?._serialized;
    if (serialized && serialized.endsWith("@lid")) {
      const resolved = await client.getContactLidAndPhone([serialized]);
      if (resolved?.[0]?.pn) {
        wid = resolved[0].pn.split("@")[0];
      }
    }
  } catch {
    // ignore
  }
  connectedAlias = wid && wid.length <= 13 ? `+${wid.slice(0, 2)} XXX-XXXX${wid.slice(-3)}` : "Demo WhatsApp";
  console.log(`[WA] WhatsApp Bridge READY (${connectedAlias})`);
  if (keepaliveTimer) clearInterval(keepaliveTimer);
  keepaliveTimer = setInterval(() => {
    if (connected) {
      client.getState().catch(() => {});
    }
  }, 55000);
});

client.on("disconnected", (reason) => {
  state = `DISCONNECTED:${reason}`;
  connected = false;
  latestQrDataUrl = null;
  latestPairingCode = null;
  if (keepaliveTimer) {
    clearInterval(keepaliveTimer);
    keepaliveTimer = null;
  }
  console.warn("[WA] Disconnected:", reason, "url=", client.pupPage?.url?.() || "");
});

client.on("auth_failure", (msg) => {
  state = `AUTH_FAILURE:${msg}`;
  connected = false;
  console.error("[WA] Auth failure:", msg);
});

client.on("call", async (call) => {
  try {
    console.log(`[WA CALL] from=${call.from} — rejecting and sending text notice`);
    await call.reject();
    const reply =
      "Assalam o Alaikum! Calls is number par supported nahi hain — baraye meherbani apna order ya sawal *text message* mein bhej dein. (Calls are not supported yet — please send a text message.)";
    await client.sendMessage(call.from, reply);
    fetch(`${BACKEND_URL}/api/messages/voice-or-call`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sender_id: call.from, event_type: "WA_CALL", reply_sent: reply }),
    }).catch(() => {});
  } catch (err) {
    console.error("[WA] Call handler error:", err.message);
  }
});

client.on("message", async (msg) => {
  try {
    if (msg.fromMe) return;
    if (!msg.from || msg.from === "status@broadcast" || msg.from.endsWith("@g.us")) return;
    if (msg.type === "ptt" || msg.type === "audio") {
      console.log(`[WA VOICE] id=${msg.from} type=${msg.type} — sending unsupported notice`);
      const reply =
        "Assalam o Alaikum! Voice messages abhi supported nahi hain — baraye meherbani apna order ya sawal *text message* mein bhej dein. (Voice notes are not supported yet — please send a text message.)";
      await client.sendMessage(msg.from, reply);
      fetch(`${BACKEND_URL}/api/messages/voice-or-call`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sender_id: msg.from, event_type: "VOICE_NOTE", reply_sent: reply }),
      }).catch(() => {});
      return;
    }
    const text = (msg.body || "").trim();
    if (!text) return;

    console.log(`[WA INCOMING] id=${msg.from} len=${text.length}`);
    let senderName = "WhatsApp User";
    let resolvedPhone = null;
    try {
      const contact = await msg.getContact();
      senderName = contact?.pushname || contact?.name || msg._data?.notifyName || "WhatsApp User";
      if (contact?.number && contact.number.length <= 13) {
        resolvedPhone = contact.number;
      }
    } catch {
      senderName = msg._data?.notifyName || "WhatsApp User";
    }
    if (!resolvedPhone && msg.from.endsWith("@c.us")) {
      resolvedPhone = msg.from.split("@")[0];
    } else if (!resolvedPhone && msg.from.endsWith("@lid")) {
      try {
        const mapped = await client.getContactLidAndPhone([msg.from]);
        const pn = mapped?.[0]?.pn;
        if (pn) {
          resolvedPhone = pn.split("@")[0];
        }
      } catch {
        // privacy-protected LID
      }
    }
    const resp = await fetch(`${BACKEND_URL}/api/messages/incoming`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        sender_id: msg.from,
        sender_name: senderName,
        phone_number: resolvedPhone,
        message: text,
        channel: "whatsapp",
      }),
    });
    if (!resp.ok) {
      console.error("[WA] Backend ingest failed:", resp.status, await resp.text());
    }
  } catch (err) {
    console.error("[WA] Message handler error:", err.message);
  }
});

const app = express();
app.use(express.json());
app.use((_req, res, next) => {
  res.header("Access-Control-Allow-Origin", "*");
  res.header("Access-Control-Allow-Headers", "Content-Type");
  next();
});

app.get("/status", (_req, res) => {
  res.json({
    connected,
    state,
    qr_available: Boolean(latestQrDataUrl),
    qr_data_url: latestQrDataUrl,
    pairing_code: latestPairingCode,
    phone_masked: connectedAlias,
    chrome_path: chromePath || "bundled",
  });
});

app.post("/pair-code", async (req, res) => {
  const raw = String(req.body?.phone_number || "");
  let digits = raw.replace(/\D/g, "");
  if (digits.startsWith("0") && digits.length === 11) {
    digits = "92" + digits.slice(1);
  }
  if (digits.length < 10 || digits.length > 15) {
    return res.status(400).json({ error: "Enter full number with country code (e.g. 923001234567)" });
  }
  try {
    const code = await client.requestPairingCode(digits, true);
    latestPairingCode = code;
    state = "WAITING_FOR_PAIRING_CODE";
    return res.json({ ok: true, pairing_code: code });
  } catch (err) {
    console.error("[WA PAIR CODE ERR]", err.message);
    return res.status(500).json({ error: err.message });
  }
});

app.post("/send", async (req, res) => {
  const { to, message } = req.body || {};
  if (!to || !message) {
    return res.status(400).json({ error: "Missing 'to' or 'message'" });
  }
  if (!connected) {
    return res.status(503).json({ error: `WhatsApp not connected (state=${state})` });
  }
  try {
    const chatId = to.includes("@") ? to : `${to.replace(/\D/g, "")}@c.us`;
    await client.sendMessage(chatId, message);
    return res.json({ ok: true, to_masked: `..${chatId.slice(-8)}` });
  } catch (err) {
    console.error("[WA SEND ERROR]", err.message);
    return res.status(500).json({ error: err.message });
  }
});

app.listen(PORT, "127.0.0.1", () => {
  console.log(`[WA Bridge] Listening on http://127.0.0.1:${PORT} -> forwarding to ${BACKEND_URL}`);
  client.initialize().catch((err) => {
    state = `INIT_ERROR:${err.message}`;
    console.error("[WA] Init error:", err.message);
  });
});
