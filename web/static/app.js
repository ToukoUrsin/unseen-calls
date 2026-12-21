"use strict";
const LANE = {
  "bare": ["Bare model", "no agent, the exercise sent straight to the model"],
  "aider": ["aider", "as installed"],
  "aider-fix": ["aider, two settings", "context size set, URL fetch off"],
  "aider-keep": ["aider + fix", "--keep-summaries"],
  "opencode": ["opencode", "as installed"],
  "goose": ["goose", "as installed"],
};
const KINDS = {summary: "history summaries", title: "session titles", session_name: "session names", commit_message: "commit messages"};
const KIND = {summary: "history summary", title: "title for the session", session_name: "session name", commit_message: "commit message", agent_step: "agent step"};
const fmt = n => n == null ? "—" : Math.round(n).toLocaleString("en-US");
const kfmt = n => n == null ? "—" : n >= 10000 ? (n / 1000).toFixed(0) + "k" : n >= 1000 ? (n / 1000).toFixed(1) + "k" : String(Math.round(n));
const sec = s => { if (s < 59.5) return s.toFixed(s < 10 ? 1 : 0) + " s"; const r = Math.round(s); return Math.floor(r / 60) + " min " + (r % 60) + " s"; };
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
const NS = "http://www.w3.org/2000/svg";
const el = (n, a = {}, p) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); if (p) p.appendChild(e); return e; };

let D = null, NUM = null, cur = null, sel = null, LV = null;
const LIVE_TASKS = ["beer-song","book-store","bottle-song","dominoes","list-ops","pig-latin","react","robot-name","scale-generator","zebra-puzzle"];
const $ = id => document.getElementById(id);

async function boot() {
  try {
    const [r, n] = await Promise.all([fetch("data/runs.json"), fetch("data/numbers.json")]);
    D = await r.json(); NUM = n.ok ? await n.json() : null;
  } catch (e) {
    $("sheet").innerHTML = '<p class="loading">Could not load the recorded runs. Reload the page to try again.</p>'; return;
  }
  const s = $("task");
  for (const t of LIVE_TASKS) if (!D.tasks.includes(t)) D.tasks.push(t);
  for (const t of D.tasks) { const o = document.createElement("option"); o.value = t; o.textContent = t.replace(/-/g, " "); s.appendChild(o); }
  const want = new URLSearchParams(location.search).get("task");
  const full = D.tasks.filter(t => D.lanes.every(l => (D.runs[t] || {})[l]));
  cur = D.tasks.includes(want) ? want : (full.includes("beer-song") ? "beer-song" : full[0] || D.tasks[0]);   // land on one that can also run live
  if (want && want !== cur) history.replaceState(null, "", "?task=" + cur);   // unknown exercise in the URL: show what is really on screen
  s.value = cur;
  s.addEventListener("change", () => { cur = s.value; sel = null; if (LV && LV.done) LV = null; history.pushState(null, "", "?task=" + cur); draw(true); liveButton(); });
  window.addEventListener("popstate", () => { const t = new URLSearchParams(location.search).get("task"); if (!t || t === cur || ![...s.options].some(o => o.value === t)) return; cur = t; s.value = t; sel = null; if (LV && LV.done) LV = null; draw(true); liveButton(); });
  let rt; addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(() => draw(false), 120); });
  $("go").addEventListener("click", goLive);
  if ($("sgo")) $("sgo").addEventListener("click", sumGo);
  $("go-msg").addEventListener("click", e => { const a = e.target.closest("a.pick"); if (!a) return; e.preventDefault(); s.value = a.dataset.t; s.dispatchEvent(new Event("change")); $("go").focus(); });
  draw(true); summary(); liveButton();
  fetch("healthz").then(x => x.json()).then(h => { if (h.model) { LIVE_MODEL = h.model; REC_MODEL = h.recorded_model || ""; liveButton(); } if (h.active && h.task === "summaries") { if (!SV) sumAttach(h.active, sessionStorage.getItem("liveRun") === h.active ? "Back on your summary check." : "A summary check is going (one live run at a time), so you are watching it."); } else if (h.active && h.task && !LV) attach(h.active, h.task, sessionStorage.getItem("liveRun") === h.active ? "Back on your live run." : "A live run on " + h.task.replace(/-/g, " ") + " is going (one runs at a time), so you are watching it."); }).catch(() => {});
  document.addEventListener("click", e => { const a = e.target.closest && e.target.closest("a.spans"); if (!a || a.closest("#ssheet")) return; e.preventDefault(); spans(a.dataset.tid, a.dataset.lane); });
  fetch("data/numbers.json").then(x => x.ok ? x.json() : null).then(n => {
    const g = {}; for (const r of (n && n.runs) || []) if (r.task.endsWith("go-counting") && (r.rep || 1) === 1) g[r.harness] = r;
    if (!g.aider || !g.bare) return; const p = $("head");
    p.innerHTML = "On a model aider doesn't know, it's tokens. On one exercise, go-counting, the bare model passed with <b>" + fmtN(g.bare.in_tok) + "</b> input tokens. aider sent <b>" + fmtN(g.aider.in_tok) + "</b>, " +
      (g.aider.hidden_in_tok / g.aider.in_tok > 0.45 && g.aider.hidden_in_tok / g.aider.in_tok < 0.55 ? "half" : Math.round(100 * g.aider.hidden_in_tok / g.aider.in_tok) + "%") + " of it in summaries it never showed you. <a href=\"trace/" + g.aider.trace_id + "\">See its spans</a>.";
    p.hidden = false;
  }).catch(() => {});
  fetch("data/sessions_sentry.json").then(x => x.ok ? x.json() : null).then(s => {
    if (!s) return; const a = s.all, p = $("haiku");
    /* h1 leads with the summary finding (static in index.html) */
    p.innerHTML = "And the cost aider prints leaves those calls out: over " + a.chats + " scripted chats on Claude Haiku 4.5 it printed $" + a.aider_said_session_cost.toFixed(2) + ", while Sentry's token counts come to $" + a.sentry_cost_usd.toFixed(2) + ". <b>$" + a.hidden_cost_usd.toFixed(2) + "</b> of the gap is " + a.hidden_calls + " calls aider never showed you: commit messages and chat summaries. The rest is aider estimating its own answers' tokens low.";
    p.hidden = false; sentryTable(s);
    return fetch("data/sessions_sentry_fix.json").then(x => x.ok ? x.json() : null).then(f => {
      if (!f || f.all.wrapper_said == null) return; const x = f.all, q = $("fixline"); if (!q) return; q.hidden = false;
      q.innerHTML = "<a href=\"https://github.com/ToukoUrsin/unseen-calls/blob/main/fix/aider_counted.py\">A small wrapper</a> fixes aider's count: on a rerun of the same task lists it printed <b>$" + x.wrapper_said.toFixed(2) + "</b>, and Sentry's token counts for those calls, at the same list price, come to <b>$" + x.list_usd.toFixed(2) + "</b>, the same to the cent in all " + x.chats + " chats.";
    });
  }).catch(() => {});
}

const fmtN = v => Math.round(v).toLocaleString("en-US");
setInterval(() => {   // while idle, show when another visitor's live run is going, so the button never looks dead
  if (LV && !LV.done) return;
  fetch("healthz").then(x => x.json()).then(h => {
    if (h.active && h.task === "summaries") { if (!SV || (SV.done && SV.rid !== h.active)) sumAttach(h.active, "A summary check is going (one live run at a time), so you are watching it."); return; }
    const m = $("go-msg"); if (!m || !h.active || !h.task || (LV && LV.rid === h.active)) return;
    m.innerHTML = "A live run on " + esc(h.task.replace(/-/g, " ")) + " is going right now (one runs at a time). <a href=\"#\" id=\"watch\">Watch it</a>.";
    const w = $("watch"); if (w) w.onclick = e => { e.preventDefault(); attach(h.active, h.task, "You are watching another visitor's live run on " + h.task.replace(/-/g, " ") + "."); };
  }).catch(() => {});
}, 10000);
let LIVE_MODEL = "", REC_MODEL = "";
const mname = m => (m || "").replace(/^.*\//, "");
const modelLine = m => !m || !REC_MODEL || m === REC_MODEL ? (mname(m) || "Nemotron") + ", the model of the recorded runs," : mname(m) + " (a larger Nemotron: " + mname(REC_MODEL) + ", the model of the recorded runs, is not answering on NVIDIA's free API right now),";
function liveButton() {
  const b = $("go"), m = $("go-msg"), ok = LIVE_TASKS.includes(cur);
  b.disabled = !!(LV && !LV.done) || !ok; b.textContent = "Run one exercise live";
  if (LV && !LV.done) m.textContent = "";
  else if (LV && LV.done && !LV.lost && LV.task === cur) { m.innerHTML = "<b>" + esc(livePayoff()) + "</b>" + esc("Live run finished in " + Math.round(LV.secs || 0) + " s on " + (mname(LV.model) || "Nemotron") + ". These bars are that run; change the exercise to see the recorded ones.") + insideLine(); b.textContent = "Run it again"; return; }
  else if (ok) m.textContent = "Runs the bare model and aider on " + cur.replace(/-/g, " ") + " now, on " + mname(LIVE_MODEL || REC_MODEL || "Nemotron") + " (NVIDIA's free API, reasoning off: a run usually takes 20 seconds to two minutes). Each call lands here as it happens.";
  else m.innerHTML = "This exercise links to web pages, which aider would paste in, so it only has recorded runs. To run one live, pick a link-free exercise: " + LIVE_TASKS.map(t => '<a href="?task=' + t + '" class="pick" data-t="' + t + '">' + t.replace(/-/g, " ") + "</a>").join(", ") + ".";
}

function insideLine() {
  const j = LV && LV.inside; if (!j) return LV && LV.done && !LV.lost ? " <span class=\"cap\">Waiting for Sentry's record from inside aider…</span>" : "";
  const k = j.calls_by_kind || {}, n = Object.values(k).reduce((a, b) => a + b, 0), hid = n - (k.answer || 0);
  return " Inside aider, Sentry's LiteLLM integration recorded <b>" + n + "</b> model " + (n === 1 ? "call" : "calls") + ": " + (k.answer || 0) + " for your answer, <b class=\"red\">" + (k["commit message"] || 0) + "</b> commit " + ((k["commit message"] || 0) === 1 ? "message" : "messages") + ", <b class=\"red\">" + (k.summary || 0) + "</b> " + ((k.summary || 0) === 1 ? "summary" : "summaries") + (j.trace_id ? " (<a href=\"trace/" + esc(j.trace_id) + "\">aider's own trace</a>, separate from the relay's trace above)" : "") + "." +
    ((j.errors || []).some(e => /futures after shutdown/.test(e.title || "")) ? " Sentry also filed the error behind aider issue #3700 on this run's trace: <b>RuntimeError: cannot schedule new futures after shutdown</b>, the summary aider asked for at quit and threw away. The same failure stops LiteLLM's callbacks, so those quit-time calls reach Sentry without token counts, and Sentry's token total for this run comes out lower than the stream above." : "") +
    (() => { const r = LV.runs && LV.runs.aider, rel = r && r.result && r.result.in_tok, s = j.input_tokens;
      return rel && s && Math.abs(rel - s) > 0.02 * rel ? " Input tokens for aider on this run: Sentry <b>" + fmtN(s) + "</b>, the relay <b>" + fmtN(rel) + "</b>; the " + fmtN(Math.abs(rel - s)) + " between them are in calls whose spans carry no token counts." : ""; })();
}

function insideFetch(rid, tries) {
  const again = () => { if (tries < 24) setTimeout(() => insideFetch(rid, tries + 1), 15000); };
  fetch("api/inside/" + rid).then(r => r.ok ? r.json() : null).then(j => {
    if (!LV || LV.rid !== rid) return;
    const n = j && j.calls_by_kind ? Object.values(j.calls_by_kind).reduce((a, b) => a + b, 0) : 0;
    if (n) { LV.inside = j; liveButton(); } else again();
  }).catch(again);
}

function livePayoff() {
  const r = LV && LV.runs.aider; if (!r || !r.calls.length) return "";
  const hid = r.calls.filter(c => c.hidden), hidTok = hid.reduce((s, c) => s + (c.inp || 0), 0);
  const traced = r.result.in_tok || r.calls.reduce((s, c) => s + (c.inp || 0), 0), said = r.result.self_sent;
  if (!hid.length) return "This time aider made no hidden call. ";
  return (said ? "aider told you " + kfmt(said) + " tokens sent. The relay in front of the model counted " + kfmt(traced) + ". " : "The relay in front of the model counted " + kfmt(traced) + " tokens from aider. ") +
    fmtN(hidTok) + " of them went to " + (hid.length === 1 ? "one call" : hid.length + " calls") + " aider never showed you (" + [...new Set(hid.map(c => KIND[c.kind] || c.kind))].join(", ") + "). ";
}

async function goLive() {
  if (!LIVE_TASKS.includes(cur) || (LV && !LV.done)) return;   // only link-free exercises run live; one run per tab
  const m = $("go-msg");
  $("go").disabled = true; m.textContent = "Starting…";
  let r;
  try { r = await fetch("api/live", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({task: cur})}); }
  catch (e) { m.textContent = "Could not reach the server. Try again."; $("go").disabled = false; return; }
  const j = await r.json().catch(() => ({}));
  if (!r.ok && !(r.status === 409 && j.run)) { m.textContent = j.error || "Could not start a run."; $("go").disabled = false; return; }
  if (j.task === "summaries") { m.textContent = "The summary check is going right now (one live run at a time); it is shown in the first section. Try again when it ends."; $("go").disabled = false; sumAttach(j.run, "A summary check is going, so you are watching it."); return; }
  if (!j.joined) sessionStorage.setItem("liveRun", j.run);
  attach(j.run, j.task || cur, j.joined ? (j.task && j.task !== cur ? "A live run on " + j.task.replace(/-/g, " ") + " is going, so you are watching it (one live run goes at a time). Pick " + cur.replace(/-/g, " ") + " again when it ends." : "A run on this exercise is already going, so you are watching it. One live run goes at a time.") : "");
}

function attach(rid, task, note) {
  if (cur !== task) { cur = task; $("task").value = cur; history.replaceState(null, "", "?task=" + cur); }
  const m = $("go-msg");
  LV = {task, rid, t0: null, tstart: null, note, runs: {}, lanes: ["bare", "aider"], done: false, started: performance.now()};
  for (const l of LV.lanes) LV.runs[l] = {calls: [], tools: [], result: {}, status: "starting"};
  sel = null; $("detail").hidden = true; liveButton();
  const es = new EventSource("api/live/" + rid);
  LV.timer = setInterval(drawLive, 500);
  es.onmessage = e => {
    const ev = JSON.parse(e.data), run = LV.runs[ev.harness];
    if (ev.type === "unavailable") { m.textContent = ev.message; for (const l of LV.lanes) LV.runs[l].status = "not run"; }
    else if (ev.type === "note") { m.textContent = ev.message; }
    else if (ev.type === "start") { LV.t0 = ev.t; LV.tstart = ev.t; LV.model = ev.model; for (const l of LV.lanes) LV.runs[l].status = "running"; }
    else if (ev.type === "chat" && run) {
      if (LV.t0 == null) LV.t0 = ev.t0;
      if (ev.model) LV.model = ev.model;
      run.calls.push({a: ev.t0 - LV.t0, b: ev.t1 - LV.t0, wait: 0, kind: ev.kind, hidden: ev.kind !== "agent_step", inp: ev.in_tok, out: ev.out_tok,
        tools_offered: ev.tools_offered, schema: ev.schema, asked: ev.tools || [], head: ev.head || "", text: ev.text || "", err: ev.status !== 200 ? "status " + ev.status : null});
    } else if (ev.type === "tool" && run) run.tools.push({a: ev.t0 - LV.t0, b: ev.t1 - LV.t0, tool: ev.tool, err: ev.error});
    else if (ev.type === "end" && run) {
      const sent = (ev.self_report || "").match(/Tokens: ([0-9.]+)(k?) sent/g);
      run.result = {passed: ev.passed, tests_passed: ev.tests_passed, tests_failed: ev.tests_failed, test_line: ev.test_line, exit_code: ev.exit_code, in_tok: ev.in_tok,
        timeout: ev.exit_code === 124, trace_id: ev.trace_id,
        self_sent: sent ? sent.reduce((s, x) => { const q = x.match(/([0-9.]+)(k?)/); return s + parseFloat(q[1]) * (q[2] ? 1000 : 1); }, 0) : null};
      run.status = "";
    } else if (ev.type === "done") { LV.done = true; LV.secs = LV.tstart ? ev.t - LV.tstart : (performance.now() - LV.started) / 1000; es.close(); clearInterval(LV.timer); liveButton(); insideFetch(LV.rid, 0); }
    drawLive();
  };
  es.onerror = () => {   // the browser reconnects by itself and the server resumes after the last event it sent
    if (LV.done) return;
    if (es.readyState === 2) { m.textContent = "Lost the live stream. The run is still traced in Sentry: reload in a minute to see it."; LV.done = true; LV.lost = true; clearInterval(LV.timer); liveButton(); }
  };
  drawLive();
}

function drawLive() {
  if (!LV || LV.task !== cur) return;
  const el2 = LV.tstart ? Date.now() / 1000 - LV.tstart : (performance.now() - LV.started) / 1000;
  const m = $("go-msg");
  if (!LV.done) m.textContent = (LV.note ? LV.note + " " : "") + "Live: " + Math.round(el2) + " s on " + (mname(LV.model) || "Nemotron") + ". Every bar below is a real call landing now.";
  renderSheet($("sheet"), $("notes"), LV.runs, LV.lanes, {animate: false, src: "live", tmin: LV.done ? 1 : Math.max(20, el2 * 1.1)});
  if (sel && sel.src === "live") detail();
}

function draw(animate) {
  if (LV && LV.task === cur) return drawLive();
  const runs = D.runs[cur] || {};
  const lanes = D.lanes.filter(l => runs[l]);
  if (!lanes.length) { $("sheet").innerHTML = '<p class="loading">No recorded run for this exercise. Run one exercise live above.</p>'; $("notes").innerHTML = ""; $("detail").hidden = true; return; }
  renderSheet($("sheet"), $("notes"), runs, lanes, {animate, src: "rec"});
  if (sel && sel.src === "rec") detail(); else if (!sel || sel.src === "sum") $("detail").hidden = true;
}

function renderSheet(sheet, notesEl, runs, lanes, opts) {
  const animate = opts.animate;
  let tmax = opts.tmin || 1, imax = 1;
  for (const l of lanes) {
    for (const c of runs[l].calls) { tmax = Math.max(tmax, c.b); imax = Math.max(imax, c.inp); }
    for (const t of runs[l].tools) tmax = Math.max(tmax, t.b);
  }
  tmax *= 1.04;
  sheet.innerHTML = "";
  const narrow = matchMedia("(max-width:860px)").matches;
  const notes = []; let noteN = 0;
  for (const l of lanes) {
    const run = runs[l], res = run.result || {};
    const row = document.createElement("div"); row.className = "row";
    const [name, sub] = LANE[l] || [l, ""];
    row.innerHTML = '<div class="lane"><b>' + esc(name) + '</b><span>' + esc(sub) + '</span></div><div class="track"></div>';
    const track = row.children[1];
    sheet.appendChild(row);
    const W = Math.max(200, track.clientWidth), hasHid = run.calls.some(c => c.hidden);
    const top = hasHid && !narrow ? 30 : 10, H = top + 54, base = top + 22;
    const x = t => (t / tmax) * (W - 2) + 1;
    const svg = el("svg", {viewBox: "0 0 " + W + " " + H, height: H, role: "img", "aria-label": name + ": " + run.calls.length + " model calls, " + run.tools.length + " tool runs"}, track);
    const g = el("g", {class: animate ? "reveal" : ""}, svg);
    el("line", {x1: 0, x2: W, y1: base, y2: base, stroke: "#d3d3cd", "stroke-width": 1}, g);
    const hid = [];
    run.calls.forEach((c, i) => {
      const h = 3 + 26 * Math.sqrt(c.inp / imax);
      const x0 = x(c.a), xw = x(c.a + c.wait), x1 = Math.max(x(c.b), xw + 2);
      if (c.wait > 0.3) el("line", {x1: x0, x2: xw, y1: base, y2: base, stroke: "#55534c", "stroke-width": 1, "stroke-dasharray": "1 3"}, g);
      const b = el("g", {class: "bar", tabindex: 0, role: "button",
        "aria-label": (c.hidden ? "Hidden call, " + KIND[c.kind] : "Model call " + (i + 1)) + (c.failed ? ", never answered (rate limited, " + (c.tries || 1) + " tries)" : !c.inp && !c.out ? ", no answer: the stream ended with no tokens counted" : ", " + fmt(c.inp) + " tokens sent") + ", " + sec(c.b - c.a)}, g);
      const hh = c.failed ? 8 : h;
      const r = el("rect", {class: "hit", x: xw, y: base - hh / 2, width: Math.max(2, x1 - xw), height: hh, fill: c.failed ? "#f6f6f3" : c.hidden ? "url(#hatch)" : "#1c1b18"}, b);
      if (c.failed) { r.setAttribute("stroke", c.hidden ? "#b8261b" : "#55534c"); r.setAttribute("stroke-width", "1"); r.setAttribute("stroke-dasharray", "3 2"); }
      else if (c.hidden) { r.setAttribute("stroke", "#b8261b"); r.setAttribute("stroke-width", "1"); }
      const pick = () => { sel = {l, i, src: opts.src}; detail(); sheet.querySelectorAll(".bar.sel").forEach(e => e.classList.remove("sel")); b.classList.add("sel"); };
      b.addEventListener("click", pick);
      b.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
      if (sel && sel.src === opts.src && sel.l === l && sel.i === i) b.classList.add("sel");
      if (c.hidden) hid.push({x: xw + 0.5, top: base - hh / 2, kind: c.kind, inp: c.inp, failed: c.failed});
    });
    if (hid.length) {
      noteN++;
      const kinds = {};
      for (const z of hid) { const q = kinds[z.kind] || (kinds[z.kind] = {n: 0, inp: 0, f: 0}); if (z.failed) q.f++; else { q.n++; q.inp += z.inp; } }
      const text = Object.entries(kinds).map(([kk, q]) => (q.n ? q.n + " " + (q.n === 1 ? KIND[kk] : KINDS[kk] || KIND[kk]) + ", " + fmt(q.inp) + " tokens" : "") + (q.f ? (q.n ? " (+" : "") + q.f + " more rate-limited away" + (q.n ? ")" : "") : "")).join("; ") + ", never shown";
      notes.push({n: noteN, lane: name, text});
      const xs = hid.map(z => z.x), lo = Math.min(...xs), hi = Math.max(...xs);
      if (!narrow) {
        const tw = text.length * 7, tx = Math.max(0, Math.min(lo, W - tw));
        for (const z of hid) el("line", {class: "note-l", x1: z.x, x2: z.x, y1: z.top, y2: 18}, g);
        el("line", {class: "note-l", x1: Math.min(lo, tx), x2: Math.max(hi, Math.min(lo, tx) + 8), y1: 18, y2: 18}, g);
        const t = el("text", {class: "note-t", x: tx, y: 13}, g); t.textContent = text;
        requestAnimationFrame(() => { try { const w = t.getComputedTextLength(); if (w && tx + w > W) t.setAttribute("x", Math.max(0, W - w)); } catch (e) {} });
      } else {
        const t = el("text", {x: lo > W - 90 ? W - 1 : lo, y: Math.min(...hid.map(z => z.top)) - 4, "font-size": 11, fill: "#b8261b", "text-anchor": lo > W - 90 ? "end" : "start"}, g); t.textContent = "hidden, note " + noteN + " ↓";
      }
    }
    for (const t of run.tools) {
      const tx = x(t.a), tw = Math.max(1, x(t.b) - tx);
      if (t.err) { const ci = el("circle", {cx: tx, cy: base + 22, r: 3.2, fill: "none", stroke: "#1c1b18", "stroke-width": 1.2}, g); el("title", {}, ci).textContent = t.tool + " failed (" + (t.kind || "error").replace(/_/g, " ") + ")" + (t.out ? ": " + t.out.slice(0, 160) : ""); }
      el("rect", {x: tx, y: base + 15, width: tw, height: 1, fill: "#55534c"}, g);
      el("rect", {x: tx, y: base + 13, width: 1, height: 6, fill: "#55534c"}, g);
    }
    if (!run.calls.length) { const t = el("text", {x: 2, y: base - 6, "font-size": 12, fill: "#55534c"}, g); t.textContent = run.status || "no model calls recorded"; }
    else if (run.status) { const t = el("text", {x: W - 2, y: base + 34, "font-size": 12, fill: "#55534c", "text-anchor": "end"}, g); t.textContent = run.status; }
    // results column
    const dl = document.createElement("div"); dl.className = "res";
    const tests = res.tests_passed == null ? "—" : !res.tests_passed && !res.tests_failed ? "no result" + (res.test_line ? " (pytest: " + esc(res.test_line) + ")" : "") : res.tests_passed + " / " + (res.tests_passed + (res.tests_failed || 0));
    const said = res.self_sent;
    const traced = res.in_tok || run.calls.reduce((s, c) => s + c.inp, 0);
    let h = "";
    if (said) h += "<div><span>Agent told you</span><b>" + kfmt(said) + "</b></div>";   // only when the agent's own count is in its saved output
    h += "<div><span>Relay's trace (in Sentry) shows</span><b class=\"" + (said && traced > said * 1.15 ? "gap" : "") + "\">" + kfmt(traced) + "</b></div>";
    const ok = res.passed;
    h += "<div><span>Test cases passed</span><b class=\"" + (ok === false ? "fail" : "") + "\">" + tests + (res.timeout ? ", timed out" : res.exit_code && ok ? ", exit " + res.exit_code : "") + "</b></div>";
    if (res.trace_id) h += "<div><span>Relay's trace in Sentry (searchable a few minutes after the run)</span><b><a class=\"spans\" data-tid=\"" + esc(res.trace_id) + "\" data-lane=\"" + esc(name) + "\" href=\"trace/" + esc(res.trace_id) + "\">spans</a></b></div>";
    dl.innerHTML = h; row.appendChild(dl);
  }
  // shared hatch pattern
  const defs = el("svg", {width: 0, height: 0, style: "position:absolute"});
  const p = el("pattern", {id: "hatch", width: 4, height: 4, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)"}, el("defs", {}, defs));
  el("rect", {width: 4, height: 4, fill: "#f3ddd6"}, p); el("rect", {width: 2, height: 4, fill: "#b8261b"}, p);
  sheet.prepend(defs);
  // axis
  const ax = document.createElement("div"); ax.className = "axis"; ax.innerHTML = "<div></div><div class=\"track\"></div><div class=\"res\">seconds from first call</div>";
  sheet.appendChild(ax);
  const at = ax.children[1], AW = Math.max(200, at.clientWidth), asvg = el("svg", {viewBox: "0 0 " + AW + " 22", height: 22}, at);
  const step = niceStep(tmax / (narrow ? 4 : 9));
  for (let s = 0; s <= tmax; s += step) {
    const xx = (s / tmax) * (AW - 2) + 1;
    el("line", {x1: xx, x2: xx, y1: 0, y2: 5, stroke: "#1c1b18"}, asvg);
    const t = el("text", {x: xx, y: 17, "font-size": 11, fill: "#55534c", "text-anchor": s === 0 ? "start" : "middle"}, asvg); t.textContent = (+s.toPrecision(6)) + (s === 0 ? " s" : "");
  }
  notesEl.innerHTML = notes.map(n => "<li><b>" + esc(n.lane) + "</b>: " + esc(n.text) + "</li>").join("");
}
function niceStep(r) { const p = Math.pow(10, Math.floor(Math.log10(r))); for (const m of [1, 2, 5, 10]) if (m * p >= r) return m * p; return 10 * p; }

function detail() {
  const src = sel.src === "sum" ? SV.runs : sel.src === "live" ? LV.runs : D.runs[cur];
  const run = src[sel.l], c = run && run.calls[sel.i], box = sel.src === "sum" ? $("sdetail") : $("detail");
  if (!c) { box.hidden = true; return; }
  const [name] = LANE[sel.l] || [sel.l];
  box.hidden = false;
  box.innerHTML = "<h3>" + esc(name) + ", call " + (sel.i + 1) + " of " + run.calls.length + (c.hidden ? ' <span class="hk">· ' + esc(KIND[c.kind]) + ", not shown to you</span>" : "") + "</h3>" +
    "<dl>" +
    "<dt>Started</dt><dd>" + c.a.toFixed(1) + " s</dd>" +
    "<dt>Took</dt><dd>" + sec(c.b - c.a) + (c.wait > 0.3 ? " (" + sec(c.wait) + " waiting on rate limit)" : "") + "</dd>" +
    "<dt>Tokens sent</dt><dd>" + fmt(c.inp) + "</dd>" +
    "<dt>Tokens back</dt><dd>" + fmt(c.out) + "</dd>" +
    "<dt>Tools offered</dt><dd>" + (c.tools_offered || "none") + (c.schema ? " (" + fmt(c.schema) + " chars of schema)" : "") + "</dd>" +
    "<dt>Tools asked for</dt><dd>" + (c.asked.length ? esc(c.asked.join(", ")) : "none") + "</dd>" +
    (c.failed ? "<dt>Result</dt><dd>Never answered: the free endpoint rate-limited it " + (c.tries || 1) + " times and the agent gave up</dd>" : c.err ? "<dt>Error</dt><dd>" + esc(c.err) + "</dd>" : "") +
    (c.prompt_chars ? "<dt>Prompt size</dt><dd>" + fmt(c.prompt_chars) + " characters</dd>" : "") +
    (c.pasted ? "<dt>Web pages pasted in</dt><dd>" + c.pasted.map(u => esc(u.replace(/[)\]]+$/, ""))).join("<br>") + "</dd>" : "") +
    "</dl><div>" + (c.paste ? "<p class=\"cap\">The pasted page, as the model got it</p><pre>" + esc(c.paste.trim()) + "…</pre><p class=\"cap\" style=\"margin-top:12px\">Start of the prompt</p>" : "<p class=\"cap\">Start of the prompt this call sent</p>") + "<pre>" + esc((c.head || "").trim()) + "</pre>" + (c.text ? "<p class=\"cap\" style=\"margin-top:12px\">Start of the reply</p><pre>" + esc(c.text.trim()) + "</pre>" : "") + "</div>";
}

async function spans(tid, lane, tries = 0) {
  const box = $("detail"), H = "<h3 data-sp=\"" + esc(tid) + "\">" + esc(lane) + ": the spans Sentry stored for this run</h3>";
  if (tries && !box.querySelector("[data-sp=\"" + tid + "\"]")) return;   // the visitor opened something else meanwhile
  box.hidden = false; sel = null;
  if (!tries) { box.innerHTML = H + "<p class=\"cap\">Loading from Sentry…</p>"; box.scrollIntoView({block: "nearest", behavior: "smooth"}); }
  let j; try { j = await (await fetch("api/trace/" + tid)).json(); } catch (e) { j = {error: "Could not reach Sentry."}; }
  if (j.error || !j.spans || !j.spans.length) {
    const again = !j.error && tries < 60;   // a fresh live trace can take up to ~10 min to be searchable in Sentry: keep checking
    box.innerHTML = H + "<p class=\"cap\">" + esc(j.error || j.note || "No spans yet.") + (again ? " A new trace can take up to 10 minutes to show up in Sentry's search. Checking again every 15 s…" : "") + "</p>";
    if (again) setTimeout(() => spans(tid, lane, tries + 1), 15000);
    return;
  }
  const rows = j.spans.filter(s => s["span.op"] !== "function").map(s => {
    const hidden = s["relay.call_kind"] && s["relay.call_kind"] !== "agent_step";
    return "<tr" + (hidden ? " class=\"red\"" : "") + "><td>" + esc(s["span.op"] || "") + "</td><td>" + esc(s["span.description"] || "") + "</td><td>" + (s["gen_ai.usage.input_tokens"] != null ? fmt(s["gen_ai.usage.input_tokens"]) : "") +
      "</td><td>" + (s["gen_ai.usage.output_tokens"] != null ? fmt(s["gen_ai.usage.output_tokens"]) : "") + "</td><td>" + esc(s["span.status"] || "") + "</td></tr>"; }).join("");
  box.innerHTML = H + "<div class=\"tbl-wrap spans-t\"><table><thead><tr><th>op</th><th>name</th><th>tokens in</th><th>tokens out</th><th>status</th></tr></thead><tbody>" + rows +
    "</tbody></table></div><p class=\"cap\">Read live from Sentry's API (" + esc(j.source) + ", trace " + esc(tid) + "). <a href=\"trace/" + esc(tid) + "\" target=\"_blank\" rel=\"noopener\">Open as a page ↗</a></p>";
}

function checks(h) {
  const box = $("checks-t"); if (!box) return;
  const get = f => fetch("data/" + f).then(x => x.ok ? x.json() : null).catch(() => null);
  Promise.all([get("sessions_haiku_fixed.json"), get("sessions_openai.json"), get("sessions_haiku_direct.json")]).then(([f, o, d]) => {
    const links = r => (r || []).filter(z => z.trace_id).sort((a, b) => +a.task.slice(1) - +b.task.slice(1))
      .map(z => "<a href=\"trace/" + esc(z.trace_id) + "\">" + esc(z.task.slice(1)) + "</a>").join(" ");
    const usd = v => "$" + v.toFixed(2);
    const rows = [["Stock aider, Claude Haiku 4.5", h.all, usd(h.all.aider_said_session_cost), usd(h.all.cost_usd), links(h.results)]];
    if (f) rows.push(["Same chats, aider run through the fix", f.all, usd(f.all.aider_counted_minus_preamble), usd(f.all.cost_usd), links(f.results)]);
    if (o) rows.push(["gpt-4.1-mini, straight to OpenAI's API", o.all, usd(o.all.aider_said_session_cost), usd(o.all.cost_usd) + " (" + usd(o.all.billed_usd) + " with OpenAI's cache)", links(o.results)]);
    if (d) rows.push(["Claude Haiku 4.5 on aider's native Anthropic route", d.all, usd(d.all.aider_said_session_cost), usd(d.all.cost_usd), ""]);
    let t = "<div class=\"tbl-wrap\"><table><thead><tr><th>Setup</th><th>Chats</th><th>Calls not shown to you</th><th>aider showed</th><th>The API counted</th><th>Spans per chat</th></tr></thead><tbody>";
    for (const [name, a, said, counted, ln] of rows) t += "<tr><td>" + esc(name) + "</td><td>" + (a.sessions || a.sessions_list && a.sessions_list.length || (a.tasks / 8)) + "</td><td class=\"red\">" + a.hidden_calls + " of " + a.calls + "</td><td>" + said + "</td><td><b>" + counted + "</b></td><td class=\"tl\">" + (ln || "not split per chat") + "</td></tr>";
    t += "</tbody></table></div><p class=\"sum-note\">Each link opens the spans Sentry stored for that chat, read from Sentry's API, no login needed. Calls not shown to you are commit messages and history summaries. The fix is one wrapper file in the repo (fix/aider_counted.py); it changes nothing aider sends.</p>";
    box.innerHTML = t; box.parentElement.hidden = false;
  });
}

function sentryTable(s) {
  const box = $("haiku-t"); if (!box) return;
  const hh = $("hk-h"); if (hh) hh.textContent = s.all.chats + " aider chats on Claude Haiku 4.5, traced by Sentry";
  const kc = (c, k) => (c.by_kind[k] || {}).calls || 0, usd = v => "$" + v.toFixed(2);
  let t = "<div class=\"tbl-wrap\"><table><thead><tr><th>Chat</th><th>Model calls</th><th>Commit message calls</th><th>Summary calls</th><th>aider showed</th><th>Sentry's tokens at list price</th><th>#3700 at quit</th><th>Spans</th></tr></thead><tbody>";
  for (const [k, c] of Object.entries(s.chats)) t += "<tr><td>" + (c.trace_id ? "<a href=\"trace/" + c.trace_id + "\">" + k.slice(1) + "</a>" : k.slice(1)) + "</td><td>" + c.calls + "</td><td class=\"red\">" + kc(c, "commit message") + "</td><td class=\"red\">" + kc(c, "summary") + "</td><td>" + usd(c.aider_said_session_cost) + "</td><td>" + usd(c.sentry_cost_usd) + "</td><td>" + (c.issue_3700_lines ? "yes" : "no") + "</td><td>" + (c.trace_id ? "<a href=\"trace/" + c.trace_id + "\">spans</a>" : "") + "</td></tr>";
  const a = s.all; t += "<tr><td><b>All " + a.chats + "</b></td><td>" + a.calls + "</td><td class=\"red\">" + a.by_kind["commit message"].calls + "</td><td class=\"red\">" + a.by_kind.summary.calls + "</td><td><b>" + usd(a.aider_said_session_cost) + "</b></td><td><b>" + usd(a.sentry_cost_usd) + "</b></td><td>" + a.chats_with_3700 + " of " + a.chats + "</td><td></td></tr>";
  box.innerHTML = t + "</tbody></table></div><p class=\"sum-note\">Stock aider 0.86.2 run by sentry_aider.py: Sentry's LiteLLM integration records the model calls and prices their tokens, here at Haiku's list price (a summary call cut off when aider quits has no token count); aider showed is the last session cost aider printed in that chat. Eight tasks from aider's benchmark per chat, git on. Each chat number opens the spans Sentry stored for it.</p>";
  box.closest("section").hidden = false;
}

function haiku(h) {
  const box = $("haiku-t"); if (!box) return;
  const ss = h.all.sessions_list || ["s1", "s2", "s3"];
  const r = ss.map((k, i) => [String(i + 1), h[k]]).concat([["All " + ss.length, h.all]]);
  const hh = $("hk-h"); if (hh) hh.textContent = ss.length + " scripted aider chats on Claude Haiku 4.5";
  const tr = {}; (h.results || []).forEach(z => { const i = ss.indexOf(z.task); if (i >= 0 && z.trace_id) tr[String(i + 1)] = z.trace_id; });
  const n = x => x.by_kind; let t = "<div class=\"tbl-wrap\"><table><thead><tr><th>Chat</th><th>Model calls</th><th>Commit message calls</th><th>Summary calls</th><th>Share of tokens in hidden calls</th><th>aider showed</th><th>The API counted</th><th>Sentry</th></tr></thead><tbody>";
  for (const [name, x] of r) t += "<tr><td>" + name + "</td><td>" + x.calls + "</td><td class=\"red\">" + n(x).commit_message.n + "</td><td class=\"red\">" + n(x).summary.n + "</td><td class=\"red\">" + Math.round(100 * x.hidden_share_in) + "%</td><td>$" + x.aider_said_session_cost.toFixed(2) + "</td><td><b>$" + x.cost_usd.toFixed(2) + "</b></td><td>" + (tr[name] ? "<a href=\"trace/" + esc(tr[name]) + "\">spans</a>" : "") + "</td></tr>";
  t += "</tbody></table></div><p class=\"sum-note\">Stock aider, git on, eight tasks from aider's benchmark per chat. In every chat aider showed less than the API counted" + (h.all.said_under_share_min != null ? ", by " + Math.round(100 * h.all.said_under_share_min) + "% to " + Math.round(100 * h.all.said_under_share_max) + "%" : "") + ". Each chat ended with aider's own error, \"summarizer unexpectedly failed for all models\": in the trace, the same summary answered twice and thrown away. Token prices: Haiku 4.5 list price, $" + h.all.price_in_per_m + " in and $" + h.all.price_out_per_m + " out per million.</p>";
  box.innerHTML = t; box.parentElement.hidden = false;
}

function summary() {
  const box = $("summary");
  if (!NUM || !NUM.lanes) { box.innerHTML = '<p class="loading">Summary not published yet.</p>'; return; }
  const L = NUM.lanes, order = D.lanes.filter(l => L[l]);
  let h = '<div class="tbl-wrap"><table><thead><tr><th>Agent</th><th>Runs that passed (all runs, reruns included)</th><th>Tokens sent per exercise, median</th><th>Hidden calls</th><th>Share of tokens in hidden calls</th><th>Failed tool calls</th></tr></thead><tbody>';
  for (const l of order) {
    const x = L[l];
    h += "<tr><td>" + esc((LANE[l] || [l])[0]) + "</td><td>" + Math.round(100 * x.solved / x.runs) + "% <span class=\"cap\">(" + x.solved + " of " + x.runs + ")</span></td><td>" + fmt(x.median_input_tokens_per_run) + "</td><td" + (x.hidden_calls ? ' class="red"' : "") + ">" + x.hidden_calls +
      "</td><td" + (x.hidden_share_of_input > 0.005 ? ' class="red"' : "") + ">" + (x.hidden_share_of_input >= 0.1 ? Math.round(100 * x.hidden_share_of_input) : (100 * x.hidden_share_of_input).toFixed(1)) + "%</td><td>" + x.tool_errors + "</td></tr>";
  }
  h += "</tbody></table></div>";
  if (NUM.note) h += '<p class="sum-note">' + esc(NUM.note) + "</p>";
  box.innerHTML = h;
}
// ---- the summary check: stock aider and aider + fix on the same chat, live, then Sentry's record of each summary ----
let SV = null;
const SUM_MIN = 4;
async function sumGo() {
  if (SV && !SV.done) return;
  const b = $("sgo"), m = $("sgo-msg");
  b.disabled = true; m.textContent = "Starting…";
  let r;
  try { r = await fetch("api/live", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({mode: "summaries"})}); }
  catch (e) { m.textContent = "Could not reach the server. Try again."; b.disabled = false; return; }
  const j = await r.json().catch(() => ({}));
  if (r.status === 409 && j.run && j.task !== "summaries") { m.textContent = "Another visitor's live run on " + (j.task || "").replace(/-/g, " ") + " is going (one live run at a time, usually under two minutes). Try again when it ends."; b.disabled = false; return; }
  if (!r.ok && !(r.status === 409 && j.run)) { m.textContent = j.error || "Could not start the check."; b.disabled = false; return; }
  if (!j.joined) sessionStorage.setItem("liveRun", j.run);
  sumAttach(j.run, j.joined ? "A summary check is already going, so you are watching it." : "");
}

function sumAttach(rid, note) {
  if (SV && SV.rid === rid) return;
  if (SV && SV.es) { SV.es.close(); clearInterval(SV.timer); }
  SV = {rid, note, runs: {}, lanes: ["aider", "aider-keep"], done: false, started: performance.now(), tstart: null, t0: null, tasks: []};
  for (const l of SV.lanes) SV.runs[l] = {calls: [], tools: [], result: {}, status: "starting"};
  $("ssheet").hidden = false; $("sres").hidden = true; $("sgo").disabled = true;
  const es = SV.es = new EventSource("api/live/" + rid), me = SV;
  SV.timer = setInterval(sumDraw, 500);
  es.onmessage = e => {
    if (SV !== me) return;
    const ev = JSON.parse(e.data), run = SV.runs[ev.harness];
    if (ev.type === "unavailable") { $("sgo-msg").textContent = ev.message; for (const l of SV.lanes) SV.runs[l].status = "not run"; }
    else if (ev.type === "start") { SV.t0 = SV.tstart = ev.t; SV.model = ev.model; SV.tasks = ev.tasks || []; for (const l of SV.lanes) SV.runs[l].status = "running"; }
    else if (ev.type === "chat" && run) {
      if (SV.t0 == null) SV.t0 = ev.t0;
      if (ev.model) SV.model = ev.model;
      run.calls.push({a: ev.t0 - SV.t0, b: ev.t1 - SV.t0, wait: 0, kind: ev.kind, hidden: ev.kind !== "agent_step", inp: ev.in_tok, out: ev.out_tok,
        tools_offered: ev.tools_offered, schema: ev.schema, asked: ev.tools || [], head: ev.head || "", text: ev.text || "", err: ev.status !== 200 ? "status " + ev.status : null});
    } else if (ev.type === "end" && run) {
      const sent = (ev.self_report || "").match(/Tokens: ([0-9.]+)(k?) sent/g);
      run.result = {passed: ev.passed, tests_passed: ev.tests_passed, tests_failed: ev.tests_failed, test_line: ev.test_line, exit_code: ev.exit_code, in_tok: ev.in_tok,
        timeout: ev.exit_code === 124, trace_id: ev.trace_id, tasks_passed: ev.tasks_passed, tasks: ev.tasks,
        self_sent: sent ? sent.reduce((s, x) => { const q = x.match(/([0-9.]+)(k?)/); return s + parseFloat(q[1]) * (q[2] ? 1000 : 1); }, 0) : null};
      run.status = "";
    } else if (ev.type === "done") { SV.done = true; SV.secs = SV.tstart ? ev.t - SV.tstart : (performance.now() - SV.started) / 1000; es.close(); clearInterval(SV.timer); sumFetch(rid, 0); }
    sumDraw();
  };
  es.onerror = () => { if (SV !== me || SV.done) return; if (es.readyState === 2) { SV.done = SV.lost = true; clearInterval(SV.timer); $("sgo-msg").textContent = "Lost the live stream. Both chats are still traced in Sentry: reload in a few minutes."; $("sgo").disabled = false; } };
  sumDraw();
}

function sumDraw() {
  if (!SV) return;
  const el2 = SV.tstart ? Date.now() / 1000 - SV.tstart : (performance.now() - SV.started) / 1000, m = $("sgo-msg"), b = $("sgo");
  const tasks = SV.tasks.length ? " on " + SV.tasks.map(t => t.replace(/-/g, " ")).join(", ") : "";
  if (!SV.done) m.textContent = (SV.note ? SV.note + " " : "") + "Live: " + Math.round(el2) + " s on " + (mname(SV.model) || "Nemotron") + ". Stock aider (top) and aider + fix (bottom), one chat each" + tasks + "; red bars are the chat summaries.";
  else if (!SV.lost) { m.textContent = "Both chats ended after " + Math.round(SV.secs || 0) + " s" + tasks + ". " + (SV.sentry && !SV.sentry.pending ? "" : "Waiting for Sentry's record of each summary (one to five minutes)…"); b.disabled = false; b.textContent = "Run the summary check again"; }
  renderSheet($("ssheet"), $("snotes"), SV.runs, SV.lanes, {animate: false, src: "sum", tmin: SV.done ? 1 : Math.max(30, el2 * 1.1)});
  if (sel && sel.src === "sum") detail();
}

function sumFetch(rid, tries) {
  const again = () => { if (SV && SV.rid === rid && tries < 50) setTimeout(() => sumFetch(rid, tries + 1), 10000); };
  fetch("api/summaries/" + rid).then(r => r.json()).then(j => {
    if (!SV || SV.rid !== rid) return;
    SV.sentry = j.sentry; sumResult(j); sumDraw();
    if (!j.sentry || j.sentry.pending) again();
  }).catch(again);
}

function sumResult(j) {
  const box = $("sres"), s = j.sentry || {}, L = s.lanes || {};
  if (!s.found) { box.hidden = false; box.innerHTML = '<p class="sum-note">' + esc(s.error || s.note || "Waiting for Sentry…") + "</p>"; return; }
  const a = L.aider, k = L["aider-keep"], o = x => x.summary_results || {};
  const paid = x => Math.max(x.summaries_started || 0, (o(x)["summary thrown away"] || 0) + (o(x)["summary used"] || 0) + (o(x)["summary failed"] || 0));
  const row = x => "<tr><td>" + esc(x.name) + "</td><td>" + paid(x) + " <span class=\"cap\">(" + x.summary_calls + " calls, " + fmt(x.summary_input_tokens) + " tokens)</span></td><td class=\"red\"><b>" + (o(x)["summary thrown away"] || 0) + "</b></td><td><b>" + (o(x)["summary used"] || 0) + "</b></td><td>" + (o(x)["summary failed"] || 0) + "</td><td>" + fmt(x.input_tokens) + "</td><td>" + (x.trace_id ? "<a href=\"trace/" + esc(x.trace_id) + "\">spans</a>" : "") + "</td></tr>";
  box.hidden = false;
  box.innerHTML = "<p class=\"lede\">Read back from Sentry: stock aider paid for " + paid(a) + " chat summaries, threw away <b class=\"red\">" + (o(a)["summary thrown away"] || 0) + "</b> and used " + (o(a)["summary used"] || 0) + "; aider + fix paid for " + paid(k) + " and used <b>" + (o(k)["summary used"] || 0) + "</b>." +
    (a.input_tokens ? " Input tokens for the whole chat: " + fmt(a.input_tokens) + " stock, " + fmt(k.input_tokens) + " with the fix (" + Math.round(100 * k.input_tokens / a.input_tokens) + "%)." : "") + (s.pending ? " <span class=\"cap\">(Sentry is still settling; checking again.)</span>" : "") + "</p>" +
    "<div class=\"tbl-wrap\"><table><thead><tr><th>Chat</th><th>Summary calls paid for</th><th>Thrown away</th><th>Used</th><th>Failed</th><th>Input tokens, all calls</th><th>Sentry</th></tr></thead><tbody>" + row(a) + row(k) + "</tbody></table></div>" +
    "<p class=\"sum-note\">Each row is one aider chat, read from Sentry's API (environment " + esc(s.environment) + ", span op aider.summary_result, written by sentry_aider.py when aider keeps or drops a finished summary; tokens from the gen_ai.chat spans). The last summary of a chat can still be being written when the chat ends; it has no outcome. Test results swing on this free model; the point is the summaries.</p>";
}

boot();
