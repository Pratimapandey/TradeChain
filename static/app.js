// Shared helpers. NOTE: all data shown comes from the blockchain (user supplied) so it is
// always escaped with esc() before being put into HTML.
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const $ = (sel, root = document) => root.querySelector(sel);

async function api(path, opts = {}) {
  const o = { ...opts };
  if (o.json !== undefined) {
    o.method = o.method || "POST";
    o.headers = { "Content-Type": "application/json" };
    o.body = JSON.stringify(o.json);
    delete o.json;
  }
  const r = await fetch(path, o);
  let body = null;
  try { body = await r.json(); } catch (e) { body = { error: "unexpected response from server" }; }
  return { ok: r.ok, status: r.status, body };
}

function show(el, kind, text) {
  el.innerHTML = `<div class="msg ${kind}">${esc(text)}</div>`;
}
const fmtTime = (ms) => new Date(ms).toLocaleString();
const fmtUnix = (s) => new Date(s * 1000).toLocaleString();
const shortKey = (k) => (k ? k.slice(-12) : "");

const STATUS_CLASS = {
  CREATED: "b-blue", EXPORT_CLEARED: "b-blue", IN_TRANSIT: "b-blue", IMPORT_CLEARED: "b-ok",
  DELIVERED: "b-ok", HELD: "b-warn", REJECTED: "b-bad",
};
const badge = (s) => `<span class="badge ${STATUS_CLASS[s] || ""}">${esc(String(s).replace("_", " "))}</span>`;

const TYPE_LABEL = {
  REGISTER_PARTICIPANT: "Register participant", CREATE_SHIPMENT: "Create shipment", HANDOVER: "Custody handover",
  CUSTOMS_DECISION: "Customs decision", ATTACH_DOCUMENT: "Attach document", DELIVERY_CONFIRM: "Confirm delivery",
  GENESIS: "Genesis",
};
