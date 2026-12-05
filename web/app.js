const $ = (id) => document.getElementById(id);
let ws = null, mode = "auto", micLive = false, pttDown = false;
let stream = null, capCtx = null, capNode = null, playCtx = null, nextT = 0, playing = new Set();
let cur = null, pendingId = null, lats = [], camStream = null;

const PROMPTS = [
  "Yeh 1.5 ton AC stock mein hai kya? Customer Kothrud mein hai, aaj delivery chahiye.",
  "Ruko, exchange offer bhi batao.",
  "Hinjewadi se reserve kar do, 4 se 6 ka slot.",
  "55 inch Vizora TV on nahi ho raha, red light teen baar blink kar rahi hai.",
  "12 mahine EMI ka kitna aayega agar AC 38,990 ka hai?",
  "Customer ko 1 ton ka 5 star AC chahiye tha, nahi hai.",
];
PROMPTS.forEach((p) => {
  const c = document.createElement("span");
  c.className = "chip"; c.textContent = p;
  c.onclick = () => sendText(p);
  $("chips").appendChild(c);
});

// ---------- UI helpers
function status(text, cls) { const s = $("status"); s.textContent = text; s.className = "pill " + (cls || ""); }
function banner(msg) { const b = $("banner"); b.textContent = msg; b.style.display = msg ? "block" : "none"; }
function bubble(role, text) {
  const el = document.createElement("div");
  el.className = "b " + role; el.textContent = text;
  $("chat").appendChild(el); $("chat").scrollTop = 1e9; return el;
}
function addTranscript(role, text, typed) {
  if (typed || !cur || cur.role !== role) cur = { role, el: bubble(role, "") };
  cur.el.textContent += text; $("chat").scrollTop = 1e9;
  if (typed) cur = null;
}
function setEnabled(on) {
  ["mic", "btn-send", "btn-cam"].forEach((i) => ($(i).disabled = !on));
}

// ---------- audio out
function ensurePlay() {
  if (!playCtx) playCtx = new AudioContext({ sampleRate: 24000 });
  if (playCtx.state === "suspended") playCtx.resume();
}
function playPcm(buf) {
  ensurePlay();
  const i16 = new Int16Array(buf, 0, Math.floor(buf.byteLength / 2));
  const f = new Float32Array(i16.length);
  for (let i = 0; i < i16.length; i++) f[i] = i16[i] / 32768;
  const ab = playCtx.createBuffer(1, f.length, 24000);
  ab.copyToChannel(f, 0);
  const src = playCtx.createBufferSource();
  src.buffer = ab; src.connect(playCtx.destination);
  const t = Math.max(playCtx.currentTime + 0.02, nextT);
  src.start(t); nextT = t + ab.duration;
  playing.add(src); src.onended = () => playing.delete(src);
}
function stopPlayback() {
  playing.forEach((s) => { try { s.stop(); } catch (e) {} });
  playing.clear(); nextT = 0;
}

// ---------- audio in
async function startMic() {
  ensurePlay();
  stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
  });
  capCtx = new AudioContext();
  await capCtx.audioWorklet.addModule("/static/worklet.js");
  const src = capCtx.createMediaStreamSource(stream);
  capNode = new AudioWorkletNode(capCtx, "capture");
  capNode.port.onmessage = (e) => {
    if (ws && ws.readyState === 1 && micLive && (mode === "auto" || pttDown)) ws.send(e.data);
  };
  const mute = capCtx.createGain(); mute.gain.value = 0;
  src.connect(capNode); capNode.connect(mute); mute.connect(capCtx.destination);
  micLive = true; $("mic").classList.add("live");
}
function stopMic() {
  micLive = false; $("mic").classList.remove("live");
  if (stream) stream.getTracks().forEach((t) => t.stop());
  if (capCtx) capCtx.close();
  stream = capCtx = capNode = null;
}

// ---------- websocket
function connect() {
  banner("");
  status("Connecting...");
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws?mode=${mode}`);
  ws.binaryType = "arraybuffer";
  ws.onmessage = (e) => (typeof e.data === "string" ? onEvent(JSON.parse(e.data)) : playPcm(e.data));
  ws.onclose = () => { status("Disconnected"); setEnabled(false); stopMic(); $("btn-connect").textContent = "Connect"; ws = null; };
  ws.onerror = () => banner("Connection error. Is the server running?");
}
function sendJson(o) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(o)); }
function sendText(t) {
  if (!t.trim()) return;
  if (!ws || ws.readyState !== 1) { banner("Connect first."); return; }
  stopPlayback(); sendJson({ type: "text", text: t });
}

function onEvent(ev) {
  switch (ev.type) {
    case "ready":
      status("Live - " + (ev.mode === "ptt" ? "push to talk" : "open mic"), "on");
      setEnabled(true); $("btn-connect").textContent = "Disconnect";
      bubble("sys", `Connected (${ev.model}). Start the mic or type.`); break;
    case "transcript": addTranscript(ev.role, ev.text, ev.typed); break;
    case "interrupted":
      stopPlayback(); if (cur && cur.role === "model") cur.el.classList.add("cut"); cur = null; break;
    case "turn_complete": cur = null; break;
    case "latency":
      lats.push(ev.ms); $("t-last").textContent = ev.ms;
      $("t-avg").textContent = Math.round(lats.reduce((a, b) => a + b, 0) / lats.length); break;
    case "tool_call": addAct(ev); break;
    case "tool_result": finishAct(ev); break;
    case "pending_action":
      pendingId = ev.id; $("pending-sum").textContent = ev.summary; $("pending").style.display = "block"; break;
    case "action_done":
      $("pending").style.display = "none"; pendingId = null; addDone(ev.summary); break;
    case "action_cancelled": $("pending").style.display = "none"; pendingId = null; break;
    case "notice": bubble("sys", ev.message); break;
    case "error": banner(ev.message); status("Error", "err"); break;
  }
}

// ---------- activity feed
let lastAct = null;
function addAct(ev) {
  const box = $("acts"); if (box.querySelector(".hint")) box.innerHTML = "";
  const d = document.createElement("div"); d.className = "ai";
  d.innerHTML = `<div class="t"><span></span><span class="ms">running...</span></div><pre></pre>`;
  d.querySelector(".t span").textContent = ev.name;
  d.querySelector("pre").textContent = JSON.stringify(ev.args);
  box.prepend(d); lastAct = d;
}
function finishAct(ev) {
  if (lastAct) { lastAct.querySelector(".ms").textContent = ev.ms + " ms"; }
  $("t-tool").textContent = ev.ms;
  if (ev.sources && ev.sources.length) {
    const s = $("sources"); if (s.querySelector(".hint")) s.innerHTML = "";
    ev.sources.forEach((x) => {
      const c = document.createElement("span");
      c.className = "src " + x.status;
      c.textContent = `${x.title} - ${x.section} (${x.date}, ${x.status})`;
      s.prepend(c);
    });
  }
}
function addDone(text) {
  const box = $("acts"); if (box.querySelector(".hint")) box.innerHTML = "";
  const d = document.createElement("div"); d.className = "ai done"; d.textContent = text; box.prepend(d);
}

// ---------- controls
$("btn-connect").onclick = () => {
  if (ws) { ws.close(); return; }
  connect();
};
$("mic").onclick = async () => {
  if (micLive) { stopMic(); return; }
  try { await startMic(); } catch (e) { banner("Microphone unavailable: " + e.message); }
};
document.querySelectorAll("#modeSeg button").forEach((b) => (b.onclick = () => {
  if (ws) { banner("Disconnect first, then switch mode."); return; }
  mode = b.dataset.m;
  document.querySelectorAll("#modeSeg button").forEach((x) => x.classList.toggle("act", x === b));
  $("ptt").style.display = mode === "ptt" ? "inline-block" : "none";
}));
function pttStart() { if (mode !== "ptt" || pttDown || !ws) return; pttDown = true; stopPlayback(); sendJson({ type: "ptt", state: "start" }); $("ptt").classList.add("primary"); }
function pttEnd() { if (!pttDown) return; pttDown = false; sendJson({ type: "ptt", state: "end" }); $("ptt").classList.remove("primary"); }
$("ptt").onmousedown = pttStart; window.onmouseup = pttEnd;
$("ptt").ontouchstart = (e) => { e.preventDefault(); pttStart(); }; $("ptt").ontouchend = pttEnd;
window.addEventListener("keydown", (e) => { if (e.code === "Space" && e.target.tagName !== "INPUT" && !e.repeat) { e.preventDefault(); pttStart(); } });
window.addEventListener("keyup", (e) => { if (e.code === "Space") pttEnd(); });

$("btn-send").onclick = () => { sendText($("txt").value); $("txt").value = ""; };
$("txt").onkeydown = (e) => { if (e.key === "Enter") $("btn-send").click(); };
$("btn-confirm").onclick = () => pendingId && sendJson({ type: "ui_confirm", id: pendingId, ok: true });
$("btn-cancel").onclick = () => pendingId && sendJson({ type: "ui_confirm", id: pendingId, ok: false });

// camera: send one still photo of the box or product
$("btn-cam").onclick = async () => {
  if (camStream) { camStream.getTracks().forEach((t) => t.stop()); camStream = null; $("cam").style.display = "none"; return; }
  try {
    camStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
    $("vid").srcObject = camStream; $("cam").style.display = "block";
  } catch (e) { banner("Camera unavailable: " + e.message); }
};
$("btn-snap").onclick = () => {
  const v = $("vid"); if (!v.videoWidth) return;
  const s = Math.min(1, 768 / Math.max(v.videoWidth, v.videoHeight));
  const c = document.createElement("canvas"); c.width = v.videoWidth * s; c.height = v.videoHeight * s;
  c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
  sendJson({ type: "image", data: c.toDataURL("image/jpeg", 0.8).split(",")[1] });
  bubble("sys", "Photo sent. Ask what it is.");
};

// ---------- tabs + dashboard
let dashTimer = null;
function tab(name) {
  $("view-floor").style.display = name === "floor" ? "block" : "none";
  $("view-dash").style.display = name === "dash" ? "block" : "none";
  $("tab-floor").classList.toggle("act", name === "floor");
  $("tab-dash").classList.toggle("act", name === "dash");
  clearInterval(dashTimer);
  if (name === "dash") { loadDash(); dashTimer = setInterval(loadDash, 2500); }
}
$("tab-floor").onclick = () => tab("floor"); $("tab-dash").onclick = () => tab("dash");

function tile(v, l) { return `<div class="card tile"><div class="v">${v}</div><div class="l">${l}</div></div>`; }
function esc(s) { const d = document.createElement("div"); d.textContent = s == null ? "" : String(s); return d.innerHTML; }
function table(head, rows) {
  if (!rows.length) return '<span class="hint">None yet.</span>';
  return `<table><tr>${head.map((h) => `<th>${h}</th>`).join("")}</tr>${rows.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join("")}</tr>`).join("")}</table>`;
}
async function loadDash() {
  const d = await (await fetch("/api/dashboard")).json();
  const f = (x, s = "") => (x == null ? "-" : x + s);
  $("dtiles").innerHTML =
    tile(d.queries + " / " + d.tool_calls, "typed queries / tool calls") +
    tile(d.tasks_completed, "tasks completed (confirmed actions)") +
    tile(f(d.latency_p50_ms, " ms") + " / " + f(d.latency_p95_ms, " ms"), `latency p50 / p95 (n=${d.latency_count})`) +
    tile(d.lost_sales_total, "lost sales logged (incl. sample)") +
    tile(d.sessions, "voice sessions") +
    tile(d.tool_errors, "tool errors") +
    tile("$" + d.est_audio_cost_usd, `est. audio cost (${d.audio_in_min} min in, ${d.audio_out_min} min out)`) +
    tile(d.est_cost_per_task_usd == null ? "-" : "$" + d.est_cost_per_task_usd, "est. audio cost per completed task");
  const max = Math.max(1, ...d.top_missed.map((x) => x[1]));
  $("d-missed").innerHTML = d.top_missed.map((x) => `<div style="margin:6px 0"><div style="display:flex;justify-content:space-between"><span>${esc(x[0])}</span><b>${x[1]}</b></div><div class="bar" style="width:${(x[1] / max) * 100}%"></div></div>`).join("");
  $("d-questions").innerHTML = d.recent_questions.length ? d.recent_questions.map((q) => `<div style="padding:4px 0;border-bottom:1px solid var(--line)">${esc(q)}</div>`).join("") : '<span class="hint">Typed questions appear here.</span>';
  $("d-res").innerHTML = table(["Ref", "Type", "Detail"], [
    ...d.reservations.map((r) => [r.id, "reservation", `${r.qty} x ${r.sku} at ${r.location}, ${r.date} ${r.slot}`]),
    ...d.transfers.map((r) => [r.id, "transfer", `${r.qty} x ${r.sku}: ${r.frm} to ${r.to}`]),
  ]);
  $("d-tix").innerHTML = table(["Ref", "Category", "Description"], d.open_tickets.map((t) => [t.id, t.category, t.description]));
  $("d-note").textContent = d.pricing_note;
}
$("btn-reset").onclick = async () => { await fetch("/api/reset", { method: "POST" }); loadDash(); };

fetch("/api/health").then((r) => r.json()).then((h) => {
  if (!h.credentials_configured) banner("No Gemini credentials found. Add GEMINI_API_KEY to .env and restart the server.");
});
