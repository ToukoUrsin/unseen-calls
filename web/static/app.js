"use strict";
const LANE = {
  "bare": ["Bare model", "one request, no agent"],
  "aider": ["aider", "as installed"],
  "aider-fix": ["aider, fixed", "context size set, URL fetch off"],
  "opencode": ["opencode", "as installed"],
  "goose": ["goose", "as installed"],
};
const KIND = {summary: "history summary", title: "title for the session", session_name: "session name", commit_message: "commit message", agent_step: "agent step"};
const fmt = n => n == null ? "—" : Math.round(n).toLocaleString("en-US");
const kfmt = n => n == null ? "—" : n >= 10000 ? (n / 1000).toFixed(0) + "k" : n >= 1000 ? (n / 1000).toFixed(1) + "k" : String(Math.round(n));
const sec = s => s < 60 ? s.toFixed(s < 10 ? 1 : 0) + " s" : Math.floor(s / 60) + " min " + Math.round(s % 60) + " s";
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
const NS = "http://www.w3.org/2000/svg";
const el = (n, a = {}, p) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); if (p) p.appendChild(e); return e; };

let D = null, NUM = null, cur = null, sel = null;
const $ = id => document.getElementById(id);

async function boot() {
  try {
    const [r, n] = await Promise.all([fetch("data/runs.json"), fetch("data/numbers.json")]);
    D = await r.json(); NUM = n.ok ? await n.json() : null;
  } catch (e) {
    $("sheet").innerHTML = '<p class="loading">Could not load the recorded runs. Reload the page to try again.</p>'; return;
  }
  const s = $("task");
  for (const t of D.tasks) { const o = document.createElement("option"); o.value = t; o.textContent = t.replace(/-/g, " "); s.appendChild(o); }
  const want = new URLSearchParams(location.search).get("task");
  cur = D.tasks.includes(want) ? want : D.tasks[0];
  s.value = cur;
  s.addEventListener("change", () => { cur = s.value; sel = null; history.replaceState(null, "", "?task=" + cur); draw(true); });
  let rt; addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(() => draw(false), 120); });
  draw(true); summary();
}

function draw(animate) {
  const runs = D.runs[cur] || {};
  const lanes = D.lanes.filter(l => runs[l]);
  let tmax = 1, imax = 1;
  for (const l of lanes) {
    for (const c of runs[l].calls) { tmax = Math.max(tmax, c.b); imax = Math.max(imax, c.inp); }
    for (const t of runs[l].tools) tmax = Math.max(tmax, t.b);
  }
  tmax *= 1.04;
  const sheet = $("sheet"); sheet.innerHTML = "";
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
    el("line", {x1: 0, x2: W, y1: base, y2: base, stroke: "#d5cfc1", "stroke-width": 1}, g);
    let lastNoteEnd = -1e9;
    run.calls.forEach((c, i) => {
      const h = 3 + 26 * Math.sqrt(c.inp / imax);
      const x0 = x(c.a), xw = x(c.a + c.wait), x1 = Math.max(x(c.b), xw + 2);
      if (c.wait > 0.3) el("line", {x1: x0, x2: xw, y1: base, y2: base, stroke: "#55534c", "stroke-width": 1, "stroke-dasharray": "1 3"}, g);
      const b = el("g", {class: "bar", tabindex: 0, role: "button",
        "aria-label": (c.hidden ? "Hidden call, " + KIND[c.kind] : "Model call " + (i + 1)) + ", " + fmt(c.inp) + " tokens sent, " + sec(c.b - c.a)}, g);
      const r = el("rect", {class: "hit", x: xw, y: base - h / 2, width: Math.max(2, x1 - xw), height: h, fill: c.hidden ? "url(#hatch)" : "#1c1b18"}, b);
      if (c.hidden) { r.setAttribute("stroke", "#b8261b"); r.setAttribute("stroke-width", "1"); }
      const pick = () => { sel = {l, i}; detail(); sheet.querySelectorAll(".bar.sel").forEach(e => e.classList.remove("sel")); b.classList.add("sel"); };
      b.addEventListener("click", pick);
      b.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
      if (sel && sel.l === l && sel.i === i) b.classList.add("sel");
      if (c.hidden) {
        noteN++;
        const label = noteN + "  " + KIND[c.kind] + ", " + fmt(c.inp) + " tokens, not shown";
        notes.push({n: noteN, lane: name, kind: KIND[c.kind], inp: c.inp, out: c.out});
        if (!narrow) {
          let tx = Math.max(xw, lastNoteEnd + 12); const tw = label.length * 6.3;
          if (tx + tw > W) tx = Math.max(0, W - tw);
          el("line", {class: "note-l", x1: xw + 0.5, x2: xw + 0.5, y1: base - h / 2, y2: 18}, g);
          el("line", {class: "note-l", x1: xw + 0.5, x2: tx + 0.5, y1: 18, y2: 18}, g);
          const t = el("text", {class: "note-t", x: tx, y: 13}, g); t.textContent = label;
          lastNoteEnd = tx + tw;
        } else {
          const t = el("text", {x: xw + 1, y: base - h / 2 - 4, "font-size": 11, fill: "#b8261b"}, g); t.textContent = noteN;
        }
      }
    });
    for (const t of run.tools) {
      const tx = x(t.a), tw = Math.max(1, x(t.b) - tx);
      if (t.err) { el("circle", {cx: tx, cy: base + 22, r: 3.2, fill: "none", stroke: "#1c1b18", "stroke-width": 1.2}, g); }
      el("rect", {x: tx, y: base + 15, width: tw, height: 1, fill: "#55534c"}, g);
      el("rect", {x: tx, y: base + 13, width: 1, height: 6, fill: "#55534c"}, g);
    }
    if (!run.calls.length) { const t = el("text", {x: 2, y: base - 6, "font-size": 12, fill: "#55534c"}, g); t.textContent = "no model calls recorded"; }
    // results column
    const dl = document.createElement("div"); dl.className = "res";
    const tests = res.tests_passed == null ? "—" : res.tests_passed + " / " + (res.tests_passed + (res.tests_failed || 0));
    const said = res.self_sent;
    const traced = res.in_tok || run.calls.reduce((s, c) => s + c.inp, 0);
    let h = "";
    h += "<div><span>Tool said it sent</span><b>" + (said ? kfmt(said) : '<i title="This tool prints no token count" style="font-style:normal">no count</i>') + "</b></div>";
    h += "<div><span>Trace shows</span><b class=\"" + (said && traced > said * 1.15 ? "gap" : "") + "\">" + kfmt(traced) + "</b></div>";
    const ok = res.passed;
    h += "<div><span>Tests passed</span><b class=\"" + (ok === false ? "fail" : "") + "\">" + tests + (res.timeout ? ", timed out" : res.exit_code && ok ? ", exit " + res.exit_code : "") + "</b></div>";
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
    const t = el("text", {x: xx, y: 17, "font-size": 11, fill: "#55534c", "text-anchor": s === 0 ? "start" : "middle"}, asvg); t.textContent = s + (s === 0 ? " s" : "");
  }
  $("notes").innerHTML = notes.map(n => "<li><b>" + esc(n.lane) + "</b>: " + esc(n.kind) + ", " + fmt(n.inp) + " tokens sent, never shown</li>").join("");
  if (sel) detail(); else $("detail").hidden = true;
}
function niceStep(r) { const p = Math.pow(10, Math.floor(Math.log10(r))); for (const m of [1, 2, 5, 10]) if (m * p >= r) return m * p; return 10 * p; }

function detail() {
  const run = D.runs[cur][sel.l], c = run.calls[sel.i], box = $("detail");
  const [name] = LANE[sel.l] || [sel.l];
  const tools = run.tools.filter(t => t.a >= c.b - 0.01).slice(0, 0);
  box.hidden = false;
  box.innerHTML = "<h3>" + esc(name) + ", call " + (sel.i + 1) + " of " + run.calls.length + (c.hidden ? ' <span class="hk">· ' + esc(KIND[c.kind]) + ", not shown to you</span>" : "") + "</h3>" +
    "<dl>" +
    "<dt>Started</dt><dd>" + c.a.toFixed(1) + " s</dd>" +
    "<dt>Took</dt><dd>" + sec(c.b - c.a) + (c.wait > 0.3 ? " (" + sec(c.wait) + " waiting on rate limit)" : "") + "</dd>" +
    "<dt>Tokens sent</dt><dd>" + fmt(c.inp) + "</dd>" +
    "<dt>Tokens back</dt><dd>" + fmt(c.out) + "</dd>" +
    "<dt>Tools offered</dt><dd>" + (c.tools_offered || "none") + (c.schema ? " (" + fmt(c.schema) + " chars of schema)" : "") + "</dd>" +
    "<dt>Tools asked for</dt><dd>" + (c.asked.length ? esc(c.asked.join(", ")) : "none") + "</dd>" +
    (c.err ? "<dt>Error</dt><dd>" + esc(c.err) + "</dd>" : "") +
    "</dl><div><p class=\"cap\">Start of the prompt this call sent</p><pre>" + esc(c.head.trim()) + "</pre></div>";
}

function summary() {
  const box = $("summary");
  if (!NUM || !NUM.lanes) { box.innerHTML = '<p class="loading">Summary not published yet.</p>'; return; }
  const L = NUM.lanes, order = D.lanes.filter(l => L[l]);
  let h = '<div class="tbl-wrap"><table><thead><tr><th>Agent</th><th>Solved</th><th>Tokens sent per exercise, median</th><th>Hidden calls</th><th>Tokens in hidden calls</th><th>Tool errors</th></tr></thead><tbody>';
  for (const l of order) {
    const x = L[l];
    h += "<tr><td>" + esc((LANE[l] || [l])[0]) + "</td><td>" + x.solved + " / " + x.runs + "</td><td>" + fmt(x.median_input_tokens_per_run) + "</td><td" + (x.hidden_calls ? ' class="red"' : "") + ">" + x.hidden_calls +
      "</td><td" + (x.hidden_share_of_input > 0.005 ? ' class="red"' : "") + ">" + (100 * x.hidden_share_of_input).toFixed(1) + "%</td><td>" + x.tool_errors + "</td></tr>";
  }
  h += "</tbody></table></div>";
  if (NUM.note) h += '<p class="sum-note">' + esc(NUM.note) + "</p>";
  box.innerHTML = h;
}
boot();
