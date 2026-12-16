"""Live demo server: the recorded timetable (static/) plus one live run at a time.

A live run starts the bare model and unmodified aider on one Exercism exercise, both pointed at the tracing relay
(relay.py, same code as the benchmark). Every model call and tool call goes to Sentry and, as it lands, to the page
over server-sent events. aider itself runs under sentry_aider.py, so Sentry's LiteLLM integration also records every call
from inside aider, labelled by the part of aider that made it (/api/inside/<run>). The relay routes only answer requests
from this machine.
"""
import asyncio, html, json, os, re, shutil, sys, time, uuid
from pathlib import Path
import httpx
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import HTMLResponse, JSONResponse, StreamingResponse, PlainTextResponse
from starlette.routing import Route, Mount
from starlette.staticfiles import StaticFiles

import relay

HERE = Path(__file__).parent
EX = Path(os.environ.get("EXERCISES", HERE / "exercises"))
PORT = int(os.environ.get("PORT", "8080"))
MODEL = os.environ.get("LIVE_MODEL", "nvidia/nemotron-3.5-lightning-30b-a3b")
# aider gets a model name it has no metadata for, the same situation as the recorded runs on Nemotron (the relay maps
# every name to MODEL). With a name it knows, aider sizes its chat history to the model and the hidden summaries never fire.
AIDER_MODEL_NAME = os.environ.get("AIDER_MODEL_NAME", "unseen-live")
AIDER_PY = os.environ.get("AIDER_PY")   # a Python with aider and sentry-sdk: aider then runs under sentry_aider.py
LANES = ["bare", "aider"]
RUN_TIMEOUT = int(os.environ.get("LIVE_TIMEOUT", "240"))
DAILY_CAP = int(os.environ.get("LIVE_DAILY_CAP", "300"))
LIVE, STATE = {}, {"active": None, "day": None, "count": 0}
TRACE_FIRST_ASKED = {}   # trace id -> when /trace first found nothing in Sentry (stop reloading after ten minutes)

_WARM = []
class LocalOnly(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        if not _WARM: _WARM.append(1); asyncio.ensure_future(verify.cached())   # the first request after a cold start begins reading /verify's numbers from Sentry
        p = request.url.path
        if (p.startswith("/r/") or p.startswith("/end/")) and (request.client is None or request.client.host not in ("127.0.0.1", "::1")):
            return PlainTextResponse("not found", status_code=404)
        return await call_next(request)

def prompt_for(d, name):
    s = name.replace("-", "_")
    txt = (d / ".docs/instructions.md").read_text()
    if (d / ".docs/instructions.append.md").exists(): txt += (d / ".docs/instructions.append.md").read_text()
    return txt + f"\nImplement the solution in {s}.py so that the tests in {s}_test.py pass. Do not change the test file. Use only the Python standard library.\n"

async def run_lane(rid, lane, task):
    s = task.replace("-", "_"); w = Path(f"/tmp/live/{rid}/{lane}"); shutil.copytree(EX / task, w, ignore=shutil.ignore_patterns(".meta"))   # no reference solution in the workspace
    (w / ".prompt.txt").write_text(prompt_for(w, task))
    base = f"http://127.0.0.1:{PORT}/r/{lane}/{rid}/v1"
    # no secrets for the agents or for the code they write: only the DSN (public by design) and the local relay
    env = {k: v for k, v in os.environ.items() if not re.search(r"KEY|TOKEN|SECRET|PASSWORD", k)}
    env.update(HOME=str(w.parent / ("home-" + lane)), OPENAI_API_KEY="local", PYTHONUNBUFFERED="1")
    if lane == "bare":
        cmd = [sys.executable, str(HERE / "bare.py"), base, MODEL, f"{s}.py", f"{s}_test.py", ".prompt.txt"]
    else:
        # git on, as aider is installed and used: every edit is committed with a message the model writes in a call you never see
        for g in (["init", "-q"], ["add", "-A"], ["-c", "user.name=live", "-c", "user.email=live@example.invalid", "commit", "-qm", "exercise"]):
            await (await asyncio.create_subprocess_exec("git", *g, cwd=w)).wait()
        env.update(GIT_AUTHOR_NAME="live", GIT_AUTHOR_EMAIL="live@example.invalid", GIT_COMMITTER_NAME="live", GIT_COMMITTER_EMAIL="live@example.invalid")
        if AIDER_PY and os.environ.get("SENTRY_DSN"):
            env.update(SENTRY_ENV="live-aider", SENTRY_CONVERSATION_ID=f"live:{rid}", SENTRY_SESSION_NAME=f"aider live {task}")
        name = (relay.RUN_MODEL.get(rid) or "").split("/")[-1] or AIDER_MODEL_NAME   # the model this run was given, so Sentry's spans name it (aider has no metadata for either)
        cmd = ([AIDER_PY, str(HERE / "sentry_aider.py")] if AIDER_PY else ["aider"]) + ["--model", "openai/" + name, "--openai-api-base", base, "--openai-api-key", "local", "--yes-always",
               "--no-show-model-warnings", "--no-check-update", "--analytics-disable", "--no-pretty",
               "--no-fancy-input", "--no-stream", "--message-file", ".prompt.txt", f"{s}.py", "--read", f"{s}_test.py"]
    orig = (w / f"{s}_test.py").read_bytes(); t0 = time.time(); said = ""
    try:
        p = await asyncio.create_subprocess_exec(*cmd, cwd=w, env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        out, _ = await asyncio.wait_for(p.communicate(), RUN_TIMEOUT); rc = p.returncode
        said = "|".join(re.findall(r"Tokens: [0-9.]+k? sent, [0-9.]+k? received", out.decode(errors="replace")))
    except asyncio.TimeoutError:
        p.kill(); rc = 124
    except Exception as e:
        rc = 1; print("lane error", lane, e, flush=True)
    wall = round(time.time() - t0)
    (w / f"{s}_test.py").write_bytes(orig)
    t = await asyncio.create_subprocess_exec(sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"{s}_test.py",
                                             cwd=w, env={"PATH": os.environ.get("PATH", ""), "HOME": str(w)}, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    try: res = (await asyncio.wait_for(t.communicate(), 60))[0].decode(errors="replace").strip().splitlines()[-1:] or [""]
    except asyncio.TimeoutError: t.kill(); res = ["timeout"]
    np_ = int((re.search(r"(\d+) passed", res[0]) or [0, 0])[1]); nf = int((re.search(r"(\d+) (failed|error)", res[0]) or [0, 0])[1])
    info = dict(passed=nf == 0 and np_ > 0, tests_passed=np_, tests_failed=nf, test_line=res[0][-200:], exit_code=rc, harness_wall_s=wall, task=task, rep=0, self_report=said)
    async with httpx.AsyncClient() as c:
        r = await c.post(f"http://127.0.0.1:{PORT}/end/{lane}/{rid}", json=info, timeout=30)
    if r.status_code == 404:  # no model call reached the relay
        LIVE[rid]["q"].put_nowait(dict(type="end", harness=lane, run=rid, **info, in_tok=0, out_tok=0))

async def keep_awake(rid):
    """Fly stops an idle machine; a visitor who POSTs and leaves would lose the run mid-way. Ping our own public URL while it runs."""
    app_name = os.environ.get("FLY_APP_NAME")
    if not app_name: return
    async with httpx.AsyncClient() as c:
        while STATE["active"] == rid:
            try: await c.get(f"https://{app_name}.fly.dev/healthz", timeout=20)
            except Exception: pass
            await asyncio.sleep(45)

async def live_run(rid, task):
    q = LIVE[rid]["q"]
    asyncio.create_task(keep_awake(rid))
    for lane in LANES: relay.LISTENERS[(lane, rid)] = q
    try:
        m = await relay.pick_run_model(rid)   # one model for the whole run: the recorded model if it answers, else the fallback
        STATE["last_run_model"] = m or MODEL
        q.put_nowait(dict(type="start", task=task, lanes=LANES, t=time.time(), model=m or MODEL))
        for lane, x in zip(LANES, await asyncio.gather(*(run_lane(rid, lane, task) for lane in LANES), return_exceptions=True)):
            if isinstance(x, BaseException): print("lane crashed", lane, repr(x), flush=True); q.put_nowait(dict(type="end", harness=lane, run=rid, error=repr(x)[:200], in_tok=0, out_tok=0))
    finally:
        q.put_nowait(dict(type="done", t=time.time())); STATE["last_done"] = time.time()
        for lane in LANES: relay.LISTENERS.pop((lane, rid), None)
        relay.RUN_MODEL.pop(rid, None)
        STATE["active"] = None
        shutil.rmtree(f"/tmp/live/{rid}", ignore_errors=True)

async def pump(rid):
    st = LIVE[rid]
    while True:
        ev = await st["q"].get(); st["events"].append(ev); st["cond"].set(); st["cond"] = asyncio.Event()
        if ev.get("type") == "done": return

async def start(request):
    try: body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    except ValueError: return JSONResponse({"error": "body is not JSON"}, status_code=400)
    if not isinstance(body, dict): return JSONResponse({"error": "body must be a JSON object"}, status_code=400)
    code, out = begin(str(body.get("task", "")))
    return JSONResponse(out, status_code=code)

def begin(task):
    """Start a live run on one exercise, or join the one already going. Returns (http status, body)."""
    if not task: return 400, {"error": "give an exercise: POST {\"task\": \"<exercise>\"}, e.g. {\"task\": \"beer-song\"}"}
    if not (EX / task / ".docs").exists(): return 400, {"error": "not a live exercise: " + task[:60] + " (live runs use only exercises whose text links to no web page, since aider would fetch it; the others have recorded runs on the page)", "live_exercises": sorted(p.name for p in EX.iterdir() if (p / ".docs").exists())}
    day = time.strftime("%Y-%m-%d")
    if STATE["day"] != day: STATE.update(day=day, count=0)
    if STATE["count"] >= DAILY_CAP: return 429, {"error": "Today's live runs are used up. The recorded runs below are real."}
    a = STATE["active"]
    if a and a in LIVE:   # one run at a time: a second visitor watches it
        if LIVE[a]["task"] == task: return 200, {"run": a, "task": task, "joined": True, "note": "A live run on this exercise is already going (one at a time); you are watching it."}
        return 409, {"error": f"busy: one live run at a time, and a run on {LIVE[a]['task']} is going. Your {task} run was not started; ask again when it ends (GET /api/live/{a} streams it).", "run": a, "task": LIVE[a]["task"], "joined": True}
    rid = "live-" + uuid.uuid4().hex[:8]; STATE["active"] = rid; STATE["count"] += 1
    LIVE[rid] = dict(q=asyncio.Queue(), events=[], cond=asyncio.Event(), t=time.time(), task=task)
    for old in [k for k, v in LIVE.items() if time.time() - v["t"] > 1800]: LIVE.pop(old, None)
    asyncio.create_task(pump(rid)); asyncio.create_task(live_run(rid, task))
    return 200, {"run": rid, "task": task}

async def events(request):
    rid = request.path_params["rid"]
    if rid not in LIVE: return JSONResponse({"error": "no such run"}, status_code=404)
    async def gen():
        st = LIVE[rid]
        try: i = int(request.headers.get("last-event-id", "-1")) + 1   # a reconnecting browser resumes after the last event it got
        except ValueError: i = 0
        while True:
            while i < len(st["events"]):
                ev = st["events"][i]; i += 1
                yield f"id: {i - 1}\ndata: " + json.dumps(ev) + "\n\n"
                if ev.get("type") == "done": return
            try: await asyncio.wait_for(st["cond"].wait(), 15)
            except asyncio.TimeoutError: yield ": ping\n\n"
            if await request.is_disconnected(): return
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

async def health(request):
    a = STATE["active"]
    return JSONResponse({"ok": True, "run_active": a is not None, "model": relay.current_model() or MODEL, "model_is": "the model the next live run tries first (it falls back if that one does not answer)", "last_run_model": STATE.get("last_run_model"), "recorded_model": MODEL, "active": a, "task": LIVE[a]["task"] if a in LIVE else None})

# Read-only view of one run as Sentry stores it: the spans of a trace, fetched from Sentry's API, so a visitor can check
# that the page draws what Sentry recorded. Sentry trace pages need a login; this needs none.
SENTRY_READ_TOKEN = os.environ.get("SENTRY_READ_TOKEN"); SENTRY_ORG = os.environ.get("SENTRY_ORG", "touko-ursin")
SENTRY_PROJECT_ID = os.environ.get("SENTRY_PROJECT_ID", "4512580045701120"); TRACE_CACHE = {}
SNAP_DIR = Path(__file__).parent / "static" / "data" / "traces"
TRACE_FIELDS = ["precise.start_ts", "span.op", "span.description", "span.duration", "span.status", "environment",
                "tags[gen_ai.agent.name]", "tags[gen_ai.request.model]", "tags[gen_ai.usage.input_tokens,number]",
                "tags[gen_ai.usage.output_tokens,number]", "tags[relay.call_kind]", "tags[gen_ai.tool.name]", "tags[relay.tool_error_kind]",
                "tags[relay.upstream_429,number]", "tags[aider.call_kind]", "tags[gen_ai.cost.total_tokens,number]"]

async def get_trace(tid):
    if not re.fullmatch(r"[0-9a-f]{32}", tid): return 404, {"error": "not a trace id"}
    snap = SNAP_DIR / f"{tid}.json"
    if not SENTRY_READ_TOKEN:
        return (200, json.loads(snap.read_text())) if snap.exists() else (503, {"error": "trace view not configured"})
    hit = TRACE_CACHE.get(tid)
    if hit and time.time() - hit[0] < 120: return 200, hit[1]
    p = [("dataset", "spans"), ("project", SENTRY_PROJECT_ID), ("statsPeriod", "30d"), ("query", f"trace:{tid} !span.op:http.client"), ("per_page", "100"), ("sampling", "HIGHEST_ACCURACY"),
         ("sort", "precise.start_ts")] + [("field", f) for f in TRACE_FIELDS]
    clean = lambda k: k.replace("tags[", "").replace(",number]", "").replace("]", "")
    spans, cursor = [], None
    async with httpx.AsyncClient() as c:
        for _ in range(6):   # a long aider chat has a few hundred spans: follow Sentry's cursor
            r = await c.get(f"https://sentry.io/api/0/organizations/{SENTRY_ORG}/events/", params=p + ([("cursor", cursor)] if cursor else []),
                            headers={"Authorization": "Bearer " + SENTRY_READ_TOKEN}, timeout=30)
            if r.status_code != 200:
                if snap.exists(): return 200, json.loads(snap.read_text())
                return 502, {"error": "Sentry answered %d" % r.status_code}
            spans += [{clean(k): v for k, v in row.items() if v not in (None, "") and k in TRACE_FIELDS} for row in r.json().get("data", [])]
            m = re.search(r'<[^>]*cursor=([^&>]+)[^>]*>; rel="next"; results="true"', r.headers.get("link", ""))
            if not m: break
            cursor = m.group(1)
        errors = []
        try:
            r = await c.get(f"https://sentry.io/api/0/organizations/{SENTRY_ORG}/events/", params=[("dataset", "errors"), ("project", SENTRY_PROJECT_ID), ("statsPeriod", "30d"), ("query", f"trace:{tid}"),
                            ("field", "title"), ("field", "issue"), ("field", "count()")], headers={"Authorization": "Bearer " + SENTRY_READ_TOKEN}, timeout=30)
            if r.status_code == 200: errors = [{"title": e.get("title"), "issue": e.get("issue"), "events": e.get("count()")} for e in r.json().get("data", [])]
        except Exception:
            pass
    out = {"source": "Sentry API, events endpoint, dataset spans, project agent-traces", "trace_id": tid, "spans": spans, "errors": errors,
           "note": "No spans for this id. A run that just ended can take up to about five minutes to become searchable in Sentry." if not spans else None}
    if spans: TRACE_CACHE[tid] = (time.time(), out); return 200, out
    if snap.exists():  # Sentry keeps spans for 30 days; recorded runs keep a copy of its answer
        saved = json.loads(snap.read_text()); saved["source"] += " (copy saved while Sentry still had it)"; return 200, saved
    return 404, out

async def inside(request):
    """What Sentry recorded from inside aider for one live run (sentry_aider.py): model calls by the part of aider that made them."""
    rid = request.path_params["rid"]
    if not re.fullmatch(r"live-[0-9a-f]{8}", rid): return JSONResponse({"error": "not a live run id"}, status_code=400)
    if not SENTRY_READ_TOKEN: return JSONResponse({"error": "not configured"}, status_code=503)
    j = await inside_data(rid)
    return JSONResponse(j, status_code=502 if "error" in j else 200)

async def inside_data(rid):
    p = [("dataset", "spans"), ("project", SENTRY_PROJECT_ID), ("statsPeriod", "1d"), ("per_page", "20"), ("sampling", "HIGHEST_ACCURACY"),
         ("query", f"environment:live-aider span.op:gen_ai.chat gen_ai.conversation.id:live:{rid}")] + \
        [("field", f) for f in ("aider.call_kind", "trace", "count()", "sum(gen_ai.usage.input_tokens)")]
    async with httpx.AsyncClient() as c:
        r = await c.get(f"https://sentry.io/api/0/organizations/{SENTRY_ORG}/events/", params=p, headers={"Authorization": "Bearer " + SENTRY_READ_TOKEN}, timeout=30)
    if r.status_code != 200: return {"error": "Sentry answered %d" % r.status_code}
    kinds, trace_id = {}, None
    for row in r.json().get("data", []):
        k = row.get("aider.call_kind") or "unlabelled"; kinds[k] = kinds.get(k, 0) + int(row.get("count()") or 0); trace_id = trace_id or row.get("trace")
    errors = []
    if trace_id:
        pe = [("dataset", "errors"), ("project", SENTRY_PROJECT_ID), ("statsPeriod", "1d"), ("query", f"trace:{trace_id}"), ("field", "title"), ("field", "count()")]
        async with httpx.AsyncClient() as c:
            re_ = await c.get(f"https://sentry.io/api/0/organizations/{SENTRY_ORG}/events/", params=pe, headers={"Authorization": "Bearer " + SENTRY_READ_TOKEN}, timeout=30)
        if re_.status_code == 200: errors = [{"title": e.get("title"), "count": e.get("count()")} for e in re_.json().get("data", [])]
    return {"run": rid, "pending": not kinds, "calls_by_kind": kinds, "errors": errors, "input_tokens": sum(int(row.get("sum(gen_ai.usage.input_tokens)") or 0) for row in r.json().get("data", [])),
            "trace_id": trace_id, "source": "Sentry API, spans of environment live-aider recorded by Sentry's LiteLLM integration inside aider"}

import verify
async def verify_page(request):
    if request.query_params.get("format") == "json": return JSONResponse(await verify.cached())
    async def gen():   # a first line at once, so a cold start never looks like a hang
        if not verify.CACHE.get("v"): yield "Reading every number from Sentry's API (a cold start takes about 15 s)...\n\n"
        yield verify.text(await verify.cached())
    return StreamingResponse(gen(), media_type="text/plain; charset=utf-8", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

async def verify_live(request):
    task = request.query_params.get("task", "beer-song")
    return StreamingResponse(verify.live(begin, LIVE, inside_data, task), media_type="text/plain; charset=utf-8", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

async def trace(request):
    code, out = await get_trace(request.path_params["tid"])
    return JSONResponse(out, status_code=code)

def _h(s): return html.escape(str(s), quote=True)

async def trace_page(request):
    """The same spans as /api/trace, as a plain HTML table: readable without JavaScript or a Sentry login."""
    tid = request.path_params["tid"]; code, j = await get_trace(tid)
    first = TRACE_FIRST_ASKED.setdefault(tid, time.time()) if code == 404 else None
    fresh = STATE.get("active") or time.time() - STATE.get("last_done", 0) < 900   # only right after a live run can an unknown id still be on its way into Sentry
    if code == 404 and re.fullmatch(r"[0-9a-f]{32}", tid) and fresh and time.time() - first < 600:   # a valid id Sentry has not indexed yet (a run that just ended)
        return HTMLResponse("<!doctype html><meta charset=utf-8><meta http-equiv=refresh content=20><title>Not in Sentry yet</title><body style='font:16px system-ui;max-width:40em;margin:3em auto'><h1>Sentry has no spans for this trace yet</h1><p>A run that just ended can take a few minutes to become searchable in Sentry. This page reloads every 20 seconds.</p><p><a href='../'>Home page</a> · <a href='../verify'>/verify</a></p>", status_code=404)
    if code == 404 and re.fullmatch(r"[0-9a-f]{32}", tid): return HTMLResponse("<!doctype html><meta charset=utf-8><title>No such trace</title><body style='font:16px system-ui;max-width:40em;margin:3em auto'><h1>Sentry has no spans for this trace</h1><p>Sentry has nothing under this id, and no live run on this page has just ended, so it is not a trace of this project. Open a trace from <a href='../'>the home page</a> or <a href='../verify'>/verify</a>.</p>", status_code=404)
    if code == 404: return HTMLResponse("<!doctype html><meta charset=utf-8><title>Not a trace</title><body style='font:16px system-ui;max-width:40em;margin:3em auto'><h1>Not a trace id</h1><p>Sentry trace ids are 32 hex characters. Open a trace from <a href='../'>the home page</a> or <a href='../verify'>/verify</a>.</p>", status_code=404)
    rows, hid, tin, hin, hz, cost, hcost = [], 0, 0, 0, 0, 0.0, 0.0
    for s in j.get("spans") or []:
        if s.get("span.op") == "function": continue
        kind = s.get("relay.call_kind") or (s.get("aider.call_kind") if s.get("span.op") == "gen_ai.chat" else "") or ""
        it = s.get("gen_ai.usage.input_tokens"); hidden = bool(kind) and kind not in ("agent_step", "answer")
        if isinstance(it, (int, float)) and s.get("span.op") == "gen_ai.chat": tin += int(it); hin += int(it) if hidden else 0
        cs = s.get("gen_ai.cost.total_tokens")
        if isinstance(cs, (int, float)) and s.get("span.op") == "gen_ai.chat": cost += cs; hcost += cs if hidden else 0
        hid += hidden and bool(it); hz += hidden and not it
        rows.append("<tr%s><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (' class="h"' if hidden else "", _h(s.get("span.op", "")),
            _h(s.get("span.description", "")), _h(kind.replace("_", " ") + (" (hidden)" if hidden else "")), "" if it is None else f"{int(it):,}",
            "" if s.get("gen_ai.usage.output_tokens") is None else f"{int(s['gen_ai.usage.output_tokens']):,}", _h(s.get("span.status", ""))))
    head = (f"<p>{hid} hidden {'call' if hid == 1 else 'calls'} (in red, marked hidden) carried {hin:,} of {tin:,} input tokens" + (f", and {hz} more hidden {'call has' if hz == 1 else 'calls have'} no token count on the span (rate-limited away, or answered at quit after logging had shut down, as in aider issue #3700)" if hz else "") + "." + (f" Sentry priced the model calls at ${cost:.4f}, ${hcost:.4f} of it in hidden calls." if cost else "") + "</p>" if rows else
            f"<p>{_h(j.get('error') or j.get('note') or 'No spans.')}</p>")
    tiles = ("<div class=tiles>" + f"<div><b class=red>{hid + hz}</b><span>hidden model {'call' if hid + hz == 1 else 'calls'}</span></div><div><b>{hin:,}</b><span>of {tin:,} input tokens in them</span></div>"
             + (f"<div><b>${cost:.2f}</b><span>Sentry's cost, ${hcost:.2f} hidden</span></div>" if cost >= 0.01 else (f"<div><b>${cost:.4f}</b><span>Sentry's cost, ${hcost:.4f} hidden</span></div>" if cost else "")) + "</div>") if rows else ""
    errs = j.get("errors") or []
    head += ("<p class=errs><b>Errors Sentry filed on this trace:</b> " + "; ".join(f"{_h(e['title'])} ({_h(e['issue'])}, {e['events']} {'event' if e['events'] == 1 else 'events'})" for e in errs) + "</p>") if errs else ""
    body = (f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Trace {_h(tid)} · Unseen calls</title>"
            "<link rel=stylesheet href='../style.css'><style>h1{font-size:clamp(1.6rem,3.4vw,2.4rem)}.tl{word-break:break-all}td:nth-child(4),td:nth-child(5){text-align:right}td:nth-child(2),th:nth-child(2),td:nth-child(3),th:nth-child(3){text-align:left}.tiles{display:flex;flex-wrap:wrap;gap:10px 28px;margin:18px 0 8px}.tiles div{display:flex;flex-direction:column}.tiles b{font:600 1.9rem/1.1 var(--cond)}.tiles span{font-size:.82rem;color:var(--ink-2)}.tid{font:400 .8rem var(--mono);color:var(--ink-2)}@media(max-width:600px){th:first-child,td:first-child{display:none}.tl{word-break:normal;overflow-wrap:anywhere}}</style>"
            f"<main><p><a href='../'>Unseen calls</a></p><h1>The spans Sentry stored for one run</h1><p class=tid>Sentry trace {_h(tid)}</p>{tiles}{head}"
            "<div class=tbl-wrap><table><thead><tr><th>op</th><th>name</th><th>call kind</th><th>tokens in</th><th>tokens out</th><th>status</th></tr></thead><tbody>" + "".join(rows) +
            f"</tbody></table></div><footer><p>Read live from Sentry's API ({_h(j.get('source', 'Sentry'))}). <a href='../api/trace/{_h(tid)}'>Same data as JSON</a>.</p></footer></main>")
    return HTMLResponse(body, status_code=code if code != 200 else 200)

app = Starlette(routes=[Route("/api/live", start, methods=["POST"]), Route("/api/live/{rid}", events), Route("/healthz", health), Route("/api/trace/{tid}", trace), Route("/api/inside/{rid}", inside), Route("/trace/{tid}", trace_page), Route("/verify", verify_page), Route("/api/verify", verify_page), Route("/verify/live", verify_live),
                        *relay.app.routes, Mount("/", StaticFiles(directory=HERE / "static", html=True))],
                middleware=[Middleware(LocalOnly)])
