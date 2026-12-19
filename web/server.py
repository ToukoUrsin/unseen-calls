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

# The summary check: stock aider and aider with fix/aider_summaries.py (sentry_aider.py --keep-summaries), side by side on
# the same two-task chat, then what each did with its chat summaries, read back from Sentry (span op aider.summary_result).
SUMMARIES = "summaries"   # the "task" of a summary check run (it shares the one-run-at-a-time lock with the exercise runs)
SUM_TASKS = os.environ.get("SUMMARY_TASKS", "scale-generator pig-latin").split()
SUM_LANES = ["aider", "aider-keep"]
SUM_NAME = {"aider": "stock aider", "aider-keep": "aider + fix"}
SUM_ENV = os.environ.get("SUMMARY_ENV", "live-summaries")
SUM_TIMEOUT = int(os.environ.get("SUMMARY_TIMEOUT", "420"))
SUM_DAILY_CAP = int(os.environ.get("SUMMARY_DAILY_CAP", "60"))
SUM_MAX_TOKENS = int(os.environ.get("SUMMARY_MAX_TOKENS", "2500"))   # whole-file answers here are under 1,000 tokens; one test run had a 40k-token ramble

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
        if os.environ.get("LANE_LOG_DIR"): Path(os.environ["LANE_LOG_DIR"], f"{rid}-{lane}.out").write_bytes(out)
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

def sum_conv(rid, lane): return f"summaries-{lane}-{rid}"

def sum_turns(w):
    """The chat both lanes get on stdin, as bench/session_sentry.sh types it: per task /add, the request, /test, /drop.
    The exercise text goes inline (one line), so the first answer already pushes the history past the 1,024 tokens aider
    allows a model it has no metadata for, and summaries start from the first task."""
    out = []
    for t in SUM_TASKS:
        s, d = t.replace("-", "_"), w / t
        txt = (d / ".docs/instructions.md").read_text() + ((d / ".docs/instructions.append.md").read_text() if (d / ".docs/instructions.append.md").exists() else "")
        out += [f"/add {t}/{s}.py", f"/read-only {t}/{s}_test.py",
                f"Implement {t}/{s}.py so that the tests in {t}/{s}_test.py pass. Do not change the test file. Use only the Python standard library. The exercise: " + " ".join(txt.split()),
                f"/test timeout 60 python3 -m pytest -q -p no:cacheprovider {t}/{s}_test.py", "/drop"]
    return "\n".join(out) + "\n"

async def run_sum_lane(rid, lane):
    """One aider chat of the summary check: stock aider (lane aider) or aider + fix/aider_summaries.py (lane aider-keep)."""
    w = Path(f"/tmp/live/{rid}/{lane}"); w.mkdir(parents=True)
    for t in SUM_TASKS: shutil.copytree(EX / t, w / t, ignore=shutil.ignore_patterns(".meta"))
    turns = w.parent / f"turns-{lane}.txt"; turns.write_text(sum_turns(w))
    base = f"http://127.0.0.1:{PORT}/r/{lane}/{rid}/v1"
    env = {k: v for k, v in os.environ.items() if not re.search(r"KEY|TOKEN|SECRET|PASSWORD", k)}
    env.update(HOME=str(w.parent / ("home-" + lane)), OPENAI_API_KEY="local", PYTHONUNBUFFERED="1",
               GIT_AUTHOR_NAME="live", GIT_AUTHOR_EMAIL="live@example.invalid", GIT_COMMITTER_NAME="live", GIT_COMMITTER_EMAIL="live@example.invalid",
               SENTRY_ENV=SUM_ENV, SENTRY_CONVERSATION_ID=sum_conv(rid, lane), SENTRY_SESSION_NAME=f"aider summary check, {SUM_NAME[lane]}")
    for g in (["init", "-q"], ["add", "-A"], ["-c", "user.name=live", "-c", "user.email=live@example.invalid", "commit", "-qm", "exercises"]):
        await (await asyncio.create_subprocess_exec("git", *g, cwd=w)).wait()
    name = (relay.RUN_MODEL.get(rid) or "").split("/")[-1] or AIDER_MODEL_NAME
    cmd = [AIDER_PY, str(HERE / "sentry_aider.py")] + (["--keep-summaries"] if lane == "aider-keep" else []) + [
        "--model", "openai/" + name, "--openai-api-base", base, "--openai-api-key", "local", "--yes-always", "--no-show-model-warnings",
        "--no-check-update", "--analytics-disable", "--no-pretty", "--no-fancy-input", "--no-stream"]
    orig = {t: (w / t / f"{t.replace('-', '_')}_test.py").read_bytes() for t in SUM_TASKS}
    t0 = time.time(); said = ""; out = b""
    with open(turns, "rb") as stdin:
        try:
            p = await asyncio.create_subprocess_exec(*cmd, cwd=w, env=env, stdin=stdin, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
            try:
                out, _ = await asyncio.wait_for(p.communicate(), SUM_TIMEOUT); rc = p.returncode
            except asyncio.TimeoutError:   # two Ctrl-C quit aider cleanly, so sentry_aider.py still sends what it recorded
                rc = 124
                for _ in range(2):
                    try: p.send_signal(2)
                    except ProcessLookupError: pass
                    await asyncio.sleep(1)
                try: out, _ = await asyncio.wait_for(p.communicate(), 30)
                except asyncio.TimeoutError: p.kill()
        except Exception as e:
            rc = 1; print("summary lane error", lane, repr(e), flush=True)
    txt = out.decode(errors="replace"); said = "|".join(re.findall(r"Tokens: [0-9.]+k? sent, [0-9.]+k? received", txt))
    if os.environ.get("LANE_LOG_DIR"): Path(os.environ["LANE_LOG_DIR"], f"{rid}-{lane}.out").write_text(txt)
    if rc not in (0, None): print("summary lane", lane, "exit", rc, txt[-3000:], flush=True)
    wall = round(time.time() - t0)
    np_ = nf = tp = 0; lines = []
    for t in SUM_TASKS:
        s = t.replace("-", "_"); (w / t / f"{s}_test.py").write_bytes(orig[t])
        r = await asyncio.create_subprocess_exec(sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"{s}_test.py", cwd=w / t,
                                                 env={"PATH": os.environ.get("PATH", ""), "HOME": str(w)}, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        try: last = ((await asyncio.wait_for(r.communicate(), 60))[0].decode(errors="replace").strip().splitlines() or [""])[-1]
        except asyncio.TimeoutError: r.kill(); last = "timeout"
        a = int((re.search(r"(\d+) passed", last) or [0, 0])[1]); b = int((re.search(r"(\d+) (failed|error)", last) or [0, 0])[1])
        np_ += a; nf += b; tp += (b == 0 and a > 0); lines.append(f"{t}: {last[-80:]}")
    info = dict(passed=tp == len(SUM_TASKS), tests_passed=np_, tests_failed=nf, tasks_passed=tp, tasks=len(SUM_TASKS), test_line="; ".join(lines)[-600:],
                exit_code=rc, harness_wall_s=wall, task=" ".join(SUM_TASKS), rep=0, self_report=said, conversation=sum_conv(rid, lane))
    async with httpx.AsyncClient() as c:
        r = await c.post(f"http://127.0.0.1:{PORT}/end/{lane}/{rid}", json=info, timeout=30)
    if r.status_code == 404:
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
    lanes = SUM_LANES if task == SUMMARIES else LANES
    relay.RUN_MAX_TOKENS[rid] = SUM_MAX_TOKENS if task == SUMMARIES else int(os.environ.get("LIVE_MAX_TOKENS", "4000"))
    asyncio.create_task(keep_awake(rid))
    for lane in lanes: relay.LISTENERS[(lane, rid)] = q
    try:
        m = await relay.pick_run_model(rid)   # one model for the whole run: the recorded model if it answers, else the fallback
        if m is None:   # neither free model answered a one-word probe: say so now instead of letting aider wait minutes on a dead endpoint
            q.put_nowait(dict(type="unavailable", t=time.time(), message="NVIDIA's free model endpoint is not answering right now (it was asked for one word just now and did not answer), so nothing ran. Try again in a few minutes. Meanwhile /verify reads every recorded number from Sentry, and /verify/summaries opens with the totals of every summary check run so far."))
            return
        STATE["last_run_model"] = m or MODEL
        q.put_nowait(dict(type="start", task=task, lanes=lanes, t=time.time(), model=m or MODEL, **({"tasks": SUM_TASKS, "environment": SUM_ENV} if task == SUMMARIES else {})))
        jobs = [run_sum_lane(rid, lane) if task == SUMMARIES else run_lane(rid, lane, task) for lane in lanes]
        for lane, x in zip(lanes, await asyncio.gather(*jobs, return_exceptions=True)):
            if isinstance(x, BaseException): print("lane crashed", lane, repr(x), flush=True); q.put_nowait(dict(type="end", harness=lane, run=rid, error=repr(x)[:200], in_tok=0, out_tok=0))
        await asyncio.sleep(0.2)
        if task != SUMMARIES and any(e.get("type") == "end" and e.get("exit_code") == 124 for e in LIVE[rid]["events"]):
            q.put_nowait(dict(type="note", t=time.time(), message="NVIDIA's free model stopped answering during this run, so a lane hit the time limit. Try again in a minute; the recorded runs above and /verify read the same kind of calls from Sentry."))
    finally:
        q.put_nowait(dict(type="done", t=time.time())); STATE["last_done"] = time.time()
        for lane in lanes: relay.LISTENERS.pop((lane, rid), None)
        relay.RUN_MODEL.pop(rid, None); relay.RUN_MAX_TOKENS.pop(rid, None)
        STATE["active"] = None
        shutil.rmtree(f"/tmp/live/{rid}", ignore_errors=True)
        if task == SUMMARIES: asyncio.create_task(sum_poll(rid))

async def pump(rid):
    st = LIVE[rid]
    while True:
        ev = await st["q"].get(); st["events"].append(ev); st["cond"].set(); st["cond"] = asyncio.Event()
        if ev.get("type") == "done": return

async def start(request):
    try: body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    except ValueError: return JSONResponse({"error": "body is not JSON"}, status_code=400)
    if not isinstance(body, dict): return JSONResponse({"error": "body must be a JSON object"}, status_code=400)
    code, out = begin(SUMMARIES if body.get("mode") == SUMMARIES or body.get("task") == SUMMARIES else str(body.get("task", "")))
    return JSONResponse(out, status_code=code)

def begin(task):
    """Start a live run on one exercise, or join the one already going. Returns (http status, body)."""
    if not task: return 400, {"error": "give an exercise: POST {\"task\": \"<exercise>\"}, e.g. {\"task\": \"beer-song\"}, or {\"mode\": \"summaries\"} for the summary check"}
    if task == SUMMARIES:
        if not (AIDER_PY and os.environ.get("SENTRY_DSN")): return 503, {"error": "the summary check needs aider under sentry_aider.py, which this server is not set up for"}
    elif not (EX / task / ".docs").exists(): return 400, {"error": "not a live exercise: " + task[:60] + " (live runs use only exercises whose text links to no web page, since aider would fetch it; the others have recorded runs on the page)", "live_exercises": sorted(p.name for p in EX.iterdir() if (p / ".docs").exists())}
    day = time.strftime("%Y-%m-%d")
    if STATE["day"] != day: STATE.update(day=day, count=0, sum_count=0)
    if STATE["count"] >= DAILY_CAP: return 429, {"error": "Today's live runs are used up. The recorded runs below are real."}
    if task == SUMMARIES and STATE.get("sum_count", 0) >= SUM_DAILY_CAP: return 429, {"error": "Today's live summary checks are used up. The recorded runs on the page are real."}
    a = STATE["active"]
    if a and a in LIVE:   # one run at a time: a second visitor watches it
        if LIVE[a]["task"] == task: return 200, {"run": a, "task": task, "joined": True, "note": "This live run is already going (one at a time); you are watching it."}
        what = "the summary check" if LIVE[a]["task"] == SUMMARIES else f"a run on {LIVE[a]['task']}"
        return 409, {"error": f"busy: one live run at a time, and {what} is going. Yours was not started; ask again when it ends (GET /api/live/{a} streams it).", "run": a, "task": LIVE[a]["task"], "joined": True}
    rid = "live-" + uuid.uuid4().hex[:8]; STATE["active"] = rid; STATE["count"] += 1
    if task == SUMMARIES: STATE["sum_count"] = STATE.get("sum_count", 0) + 1
    LIVE[rid] = dict(q=asyncio.Queue(), events=[], cond=asyncio.Event(), t=time.time(), task=task)
    for old in [k for k, v in LIVE.items() if time.time() - v["t"] > 1800]: LIVE.pop(old, None)
    asyncio.create_task(pump(rid)); asyncio.create_task(live_run(rid, task))
    return 200, {"run": rid, "task": task, **({"tasks": SUM_TASKS} if task == SUMMARIES else {})}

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
    return JSONResponse({"ok": True, "run_active": a is not None, "model": relay.current_model() or MODEL, "model_is": "the model every live run uses (a run starts only if it answers a one-word probe)", "last_run_model": STATE.get("last_run_model"), "recorded_model": MODEL, "active": a, "task": LIVE[a]["task"] if a in LIVE else None})

# Read-only view of one run as Sentry stores it: the spans of a trace, fetched from Sentry's API, so a visitor can check
# that the page draws what Sentry recorded. Sentry trace pages need a login; this needs none.
SENTRY_READ_TOKEN = os.environ.get("SENTRY_READ_TOKEN"); SENTRY_ORG = os.environ.get("SENTRY_ORG", "touko-ursin")
SENTRY_PROJECT_ID = os.environ.get("SENTRY_PROJECT_ID", "4512580045701120"); TRACE_CACHE = {}
SITE = os.environ.get("SITE", "https://hk-sentry-2026-12-02.fly.dev")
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
    if rid in LIVE and LIVE[rid].get("task") == SUMMARIES:   # a summary check records to its own environment
        return await summaries_api(request)   # a summary check records to its own environment: answer with its read-back
    j = await inside_data(rid)
    st = LIVE.get(rid)
    if j.get("pending") and st:
        end = next((e for e in st["events"] if e.get("type") == "end" and e.get("harness") == "aider"), None)
        done = next((e.get("t") for e in st["events"] if e.get("type") == "done"), None)
        if end and end.get("exit_code") == 124 and done and time.time() - done > 300:
            j.update(pending=False, stopped=True, note="Sentry has no spans for this run's aider lane: aider was stopped at the time limit while NVIDIA's free endpoint was slow or failing, before it could send what it recorded. The relay's trace of the same run has every call that was made.")
        elif any(e.get("type") == "unavailable" for e in st["events"]):
            j.update(pending=False, stopped=True, note="Nothing ran: NVIDIA's free model endpoint was not answering.")
    return JSONResponse(j, status_code=502 if "error" in j else 200)

async def inside_data(rid):
    p = [("dataset", "spans"), ("project", SENTRY_PROJECT_ID), ("statsPeriod", "30d"), ("per_page", "20"), ("sampling", "HIGHEST_ACCURACY"),
         ("query", f"environment:live-aider span.op:gen_ai.chat gen_ai.conversation.id:live:{rid}")] + \
        [("field", f) for f in ("aider.call_kind", "trace", "count()", "sum(gen_ai.usage.input_tokens)")]
    async with httpx.AsyncClient() as c:
        r = await c.get(f"https://sentry.io/api/0/organizations/{SENTRY_ORG}/events/", params=p, headers={"Authorization": "Bearer " + SENTRY_READ_TOKEN}, timeout=30)
    if r.status_code != 200: return {"error": "Sentry answered %d" % r.status_code}
    kinds, trace_id = {}, None
    for row in r.json().get("data", []):
        k = row.get("aider.call_kind") or "unlabelled"; kinds[k] = kinds.get(k, 0) + int(row.get("count()") or 0); trace_id = trace_id or row.get("trace")
    if not kinds:   # not an exercise run: maybe a summary check (its spans are in the summary environment)
        try:
            d = await sum_sentry(rid)
            if any(l["calls"] for l in d["lanes"].values()): return {"pending": False, **d}
        except Exception: pass
    errors = []
    if trace_id:
        pe = [("dataset", "errors"), ("project", SENTRY_PROJECT_ID), ("statsPeriod", "30d"), ("query", f"trace:{trace_id}"), ("field", "title"), ("field", "count()")]
        async with httpx.AsyncClient() as c:
            re_ = await c.get(f"https://sentry.io/api/0/organizations/{SENTRY_ORG}/events/", params=pe, headers={"Authorization": "Bearer " + SENTRY_READ_TOKEN}, timeout=30)
        if re_.status_code == 200: errors = [{"title": e.get("title"), "count": e.get("count()")} for e in re_.json().get("data", [])]
    return {"run": rid, "pending": not kinds, "calls_by_kind": kinds, "errors": errors, "input_tokens": sum(int(row.get("sum(gen_ai.usage.input_tokens)") or 0) for row in r.json().get("data", [])),
            "trace_id": trace_id, "source": "Sentry API, spans of environment live-aider recorded by Sentry's LiteLLM integration inside aider",
            "note": "input_tokens can be lower than the relay's count for the same run: the summary calls aider makes at quit, when it hits aider issue #3700 (the RuntimeError in errors), reach Sentry without token counts"}

# ---- the summary check, read back from Sentry --------------------------------------------------------------------------
SUM_CACHE = {}   # run id -> (time, data) for runs this machine no longer holds

async def sum_sentry(rid):
    """What Sentry stored for one summary check: per lane, the aider.summary_result spans by outcome and the gen_ai.chat spans by part of aider."""
    async with httpx.AsyncClient() as c:
        async def q(query, fields):
            p = [("dataset", "spans"), ("project", SENTRY_PROJECT_ID), ("statsPeriod", "30d"), ("per_page", "50"), ("sampling", "HIGHEST_ACCURACY"),
                 ("environment", SUM_ENV), ("query", query)] + [("field", f) for f in fields]
            r = await c.get(f"https://sentry.io/api/0/organizations/{SENTRY_ORG}/events/", params=p, headers={"Authorization": "Bearer " + SENTRY_READ_TOKEN}, timeout=30)
            if r.status_code != 200: raise RuntimeError("Sentry answered %d" % r.status_code)
            return r.json().get("data", [])
        lanes = {}
        for lane in SUM_LANES:
            cid = sum_conv(rid, lane)
            res, chats, agents = await asyncio.gather(q(f"span.op:aider.summary_result gen_ai.conversation.id:{cid}", ["span.description", "count()"]),
                                                      q(f"span.op:gen_ai.chat gen_ai.conversation.id:{cid}", ["aider.call_kind", "trace", "count()", "sum(gen_ai.usage.input_tokens)"]),
                                                      q(f"span.op:gen_ai.invoke_agent gen_ai.conversation.id:{cid}", ["span.description", "count()"]))
            started = sum(int(row.get("count()") or 0) for row in agents if row.get("span.description") == "invoke_agent aider: chat summaries")
            kinds, toks, trace = {}, {}, None
            for row in chats:
                k = row.get("aider.call_kind") or "unlabelled"
                kinds[k] = kinds.get(k, 0) + int(row.get("count()") or 0); toks[k] = toks.get(k, 0) + int(row.get("sum(gen_ai.usage.input_tokens)") or 0)
                trace = trace or row.get("trace")
            out = {d: 0 for d in ("summary thrown away", "summary used", "summary failed")}
            for row in res: out[row.get("span.description") or "?"] = out.get(row.get("span.description") or "?", 0) + int(row.get("count()") or 0)
            lanes[lane] = {"name": SUM_NAME[lane], "conversation": cid, "summary_results": out, "calls_by_kind": kinds, "calls": sum(kinds.values()),
                           "input_tokens": sum(toks.values()), "summaries_started": started, "summary_calls": kinds.get("summary", 0), "summary_input_tokens": toks.get("summary", 0),
                           "trace_id": trace, "trace_url": f"{SITE}/trace/{trace}" if trace else None}
    return {"run": rid, "environment": SUM_ENV, "lanes": lanes, "found": all(l["calls"] for l in lanes.values()),
            "source": f"Sentry API, dataset spans, environment {SUM_ENV}: span op aider.summary_result (written by sentry_aider.py when aider keeps or drops a finished summary) and the gen_ai.chat spans of Sentry's LiteLLM integration inside aider",
            "read_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

async def sum_all():
    """Every summary check run on this page (30 days), per lane, by outcome, plus the cleanest single check: read from Sentry now."""
    out, checks = {}, {}
    async with httpx.AsyncClient() as c:
        p = [("dataset", "spans"), ("project", SENTRY_PROJECT_ID), ("statsPeriod", "30d"), ("per_page", "100"), ("sampling", "HIGHEST_ACCURACY"), ("environment", SUM_ENV),
             ("query", "span.op:aider.summary_result"), ("field", "gen_ai.conversation.id"), ("field", "span.description"), ("field", "trace"), ("field", "count()")]
        r = await c.get(f"https://sentry.io/api/0/organizations/{SENTRY_ORG}/events/", params=p, headers={"Authorization": "Bearer " + SENTRY_READ_TOKEN}, timeout=30)
        if r.status_code != 200: raise RuntimeError("Sentry answered %d" % r.status_code)
        for row in r.json().get("data", []):
            m = re.fullmatch(r"summaries-(aider(?:-keep)?)-(live-[0-9a-f]{8})", row.get("gen_ai.conversation.id") or "")
            if not m: continue
            lane, rid, d, n = m.group(1), m.group(2), row.get("span.description"), int(row.get("count()") or 0)
            out.setdefault(lane, {}); out[lane][d] = out[lane].get(d, 0) + n
            ch = checks.setdefault(rid, {}).setdefault(lane, {"trace": row.get("trace")}); ch[d] = ch.get(d, 0) + n
    best = max(((rid, v) for rid, v in checks.items() if "aider" in v and "aider-keep" in v),
               key=lambda x: min(x[1]["aider"].get("summary thrown away", 0), x[1]["aider-keep"].get("summary used", 0)), default=None)
    clean = sum(1 for v in checks.values() if (v.get("aider") or {}).get("summary thrown away") and (v.get("aider-keep") or {}).get("summary used"))
    return out, best, len(checks), clean

def sum_all_text(tot, best, n, clean):
    L = f"Every summary check run on this page so far ({n} in 30 days), read from Sentry now (span op aider.summary_result, environment {SUM_ENV}):\n" + \
        "".join(f"  {SUM_NAME[l]:<12} " + (", ".join(f"{d.replace('summary ', '')} {x}" for d, x in sorted((tot.get(l) or {}).items())) or "none yet") + "\n" for l in SUM_LANES)
    if clean is not None: L += f"{clean} of the {n} checks ran cleanly (stock threw at least one summary away and the fix used at least one); the others were cut short by NVIDIA's free endpoint or a lane that made no edit.\n"
    if best:
        rid, v = best; a, b = v["aider"], v["aider-keep"]
        L += (f"One check that ran cleanly, {rid}: stock aider threw away {a.get('summary thrown away', 0)} and used {a.get('summary used', 0)} ({SITE}/trace/{a['trace']}); "
              f"aider + fix used {b.get('summary used', 0)} and threw away {b.get('summary thrown away', 0)} ({SITE}/trace/{b['trace']}).\n")
    return L

async def sum_poll(rid):
    """After both chats end: read Sentry every 15 s until both lanes' spans are searchable and the numbers hold still (up to about 6 minutes)."""
    st = LIVE.get(rid)
    if st is None or not SENTRY_READ_TOKEN: return
    st["sentry"] = {"pending": True, "note": "waiting for Sentry to make the spans searchable (usually one to five minutes)"}
    prev, t0 = None, time.time()
    while time.time() - t0 < 390:
        await asyncio.sleep(15)
        try: j = await sum_sentry(rid)
        except Exception as e:
            st["sentry"] = dict(st["sentry"], error=str(e)[:200]); continue
        key = json.dumps(j["lanes"], sort_keys=True)
        if j["found"] and key == prev:
            st["sentry"] = dict(j, pending=False, complete=True); return
        st["sentry"] = dict(j, pending=True, note="Sentry has " + ("both chats; checking the numbers have settled" if j["found"] else "not caught up with both chats yet"))
        prev = key if j["found"] else None
    st["sentry"] = dict(st["sentry"], pending=False, complete=False, note="Sentry had not caught up within about six minutes; the trace links and /api/summaries/" + rid + " will show the spans once it has")

def sum_relay(st):
    """The same run as the tracing relay in front of the model counted it, from the run's event stream (no Sentry delay)."""
    lanes = {l: {"name": SUM_NAME[l], "calls": 0, "summary_calls": 0, "summary_in_tok": 0, "commit_calls": 0} for l in SUM_LANES}
    for ev in st["events"]:
        x = lanes.get(ev.get("harness"))
        if x is None: continue
        if ev.get("type") == "chat":
            x["calls"] += 1
            if ev.get("kind") == "summary": x["summary_calls"] += 1; x["summary_in_tok"] += int(ev.get("in_tok") or 0)
            if ev.get("kind") == "commit_message": x["commit_calls"] += 1
        elif ev.get("type") == "end":
            x.update({k: ev.get(k) for k in ("in_tok", "out_tok", "tasks_passed", "tasks", "tests_passed", "tests_failed", "exit_code", "harness_wall_s", "trace_id", "self_report", "error") if ev.get(k) is not None})
    return lanes

async def summaries_api(request):
    rid = request.path_params["rid"]
    if not re.fullmatch(r"live-[0-9a-f]{8}", rid): return JSONResponse({"error": "not a live run id"}, status_code=400)
    st = LIVE.get(rid)
    if st is not None and st["task"] != SUMMARIES: return JSONResponse({"error": "not a summary check run"}, status_code=400)
    if st is not None:
        done = any(e.get("type") == "done" for e in st["events"])
        return JSONResponse({"run": rid, "tasks": SUM_TASKS, "chats_done": done, "relay": sum_relay(st), "sentry": st.get("sentry") or {"pending": True, "note": "the chats are still running" if not done else "starting to read Sentry"}})
    if not SENTRY_READ_TOKEN: return JSONResponse({"error": "not configured"}, status_code=503)
    hit = SUM_CACHE.get(rid)
    if not hit or time.time() - hit[0] > 60:
        try: hit = SUM_CACHE[rid] = (time.time(), await sum_sentry(rid))
        except Exception as e: return JSONResponse({"error": str(e)[:200]}, status_code=502)
    j = hit[1]
    return JSONResponse({"run": rid, "chats_done": True, "sentry": dict(j, pending=not j["found"], complete=j["found"], note=None if j["found"] else "no summary spans for this run in Sentry (yet): a run cut off by a server restart leaves none")}, status_code=200 if j["found"] else 202)

def sum_text(rid, sen, rel, fair=True):
    """The result block of /verify/summaries."""
    L = []
    lanes = (sen or {}).get("lanes") or {}
    if lanes and (sen or {}).get("found"):
        L.append(f"What each aider did with the chat summaries it paid for, read back from Sentry (environment {SUM_ENV}, span op aider.summary_result):")
        for lane in SUM_LANES:
            x = lanes[lane]; o = x["summary_results"]; n = sum(o.values())
            st_ = max(x["summaries_started"], n)
            L.append(f"  {x['name']:<12} {st_} {'summary' if st_ == 1 else 'summaries'} started ({x['summary_calls']} model {'call' if x['summary_calls'] == 1 else 'calls'} answered, {x['summary_input_tokens']:,} tokens in): "
                     f"{o.get('summary thrown away', 0)} thrown away, {o.get('summary used', 0)} used, {o.get('summary failed', 0)} failed" + (f"; {st_ - n} still being written when the chat ended" if st_ > n else ""))
        a, b = lanes["aider"], lanes["aider-keep"]
        L.append(f"Input tokens, every model call of each chat (Sentry, gen_ai.chat spans): stock aider {a['input_tokens']:,} in {a['calls']} calls; aider + fix {b['input_tokens']:,} in {b['calls']} calls" +
                 (f" ({round(100 * b['input_tokens'] / a['input_tokens'])}% of stock)" if a["input_tokens"] and fair else "") + ".")
        L.append("Traces (the spans as Sentry stored them, no login):")
        for lane in SUM_LANES: L.append(f"  {lanes[lane]['name']:<12} {lanes[lane]['trace_url'] or '(no trace id yet)'}")
        L.append("'Thrown away': aider paid for the summary, then dropped it because the history had grown while it was written (the edit notice it appends). 'Used': the summary replaced the history. The fix is fix/aider_summaries.py. In a two-task chat the input saving swings a lot from run to run (from about two thirds down to none, when the fixed lane's answers run longer); the post's 8-task chats, where the history has time to grow, saved about half. Test results on this free model also swing from run to run.")
    else:
        L.append("Sentry had not made both chats searchable yet (" + ((sen or {}).get("error") or (sen or {}).get("note") or "no answer") + ").")
        for lane in SUM_LANES:
            if (lanes.get(lane) or {}).get("calls"): L.append(f"  {SUM_NAME[lane]}: Sentry has {lanes[lane]['calls']} calls so far, summaries {json.dumps(lanes[lane]['summary_results'])}")
        L.append(f"  Read it again in a few minutes: curl -s {SITE}/api/summaries/{rid}")
        for lane in SUM_LANES:
            if (rel.get(lane) or {}).get("trace_id"): L.append(f"  relay's trace of {SUM_NAME[lane]}: {SITE}/trace/{rel[lane]['trace_id']}")
    return "\n".join(L) + "\n"

SUM_KIND = {"agent_step": "answer", "summary": "chat summary (not shown to you)", "commit_message": "commit message (not shown to you)"}

LAST_SUM = Path(os.environ.get("LAST_SUM", "/data/last_summary_check.txt") if Path("/data").is_dir() else "/tmp/last_summary_check.txt")
async def verify_summaries(request):
    async def gen():
        if SENTRY_READ_TOKEN:
            try:
                tot, best, n, clean = await sum_all()
                yield sum_all_text(tot, best, n, clean) + ("" if "totals" in request.query_params else "Now a fresh check, so you can watch it happen.\n\n")
            except Exception: pass
        if "totals" in request.query_params: return   # only the totals, no new run
        t_wait, said = time.time(), False
        while True:
            if await request.is_disconnected(): return   # a reader who left must not start a seven-minute run
            code, r = begin(SUMMARIES)
            if code == 200: break
            if code == 409 and r.get("run") and time.time() - t_wait < 600:   # another visitor's exercise run: wait for it, then start
                if not said: yield f"Another visitor's live run on {r.get('task')} is going (one live run at a time). Waiting for it to end, then starting the summary check...\n"; said = True
                await asyncio.sleep(5); continue
            yield f"Could not start the summary check: {r.get('error')}\n"; return
        rid = r["run"]
        yield ((f"The summary check {rid} is already going (one live run at a time), so this follows it.\n" if r.get("joined") else f"Started the summary check {rid}.\n") +
               f"Stock aider 0.86.2 and aider + fix (sentry_aider.py --keep-summaries, fix/aider_summaries.py), side by side, each one chat of the same {len(SUM_TASKS)} tasks: {', '.join(SUM_TASKS)}.\n"
               "Per task: /add the file, the request, /test, /drop, as bench/session_sentry.sh types it. Model: NVIDIA's free Nemotron (reasoning off); aider has no metadata for it, so it keeps 1,024 tokens of history and summarizes the rest.\n"
               "Each model call as it lands (from the tracing relay in front of the model). This takes three to eight minutes, depending on how busy NVIDIA's free endpoint is:\n")
        i, t0 = 0, time.time(); last_out = time.time()
        while time.time() - t0 < SUM_TIMEOUT + 240:
            s = LIVE.get(rid)
            if not s: break
            n0 = i
            while i < len(s["events"]):
                ev = s["events"][i]; i += 1
                if ev.get("type") == "start" and ev.get("model"): yield f"  (model: {ev['model']})\n"
                elif ev.get("type") == "unavailable": yield "\n" + ev["message"] + "\n"; return
                elif ev.get("type") == "chat" and (ev.get("status") not in (None, 200) or not ev.get("in_tok")):
                    yield f"  {SUM_NAME.get(ev.get('harness'), ev.get('harness')):<12} model call failed" + (f" (HTTP {ev.get('status')})" if ev.get("status") not in (None, 200) else " (empty answer)") + " from NVIDIA's free endpoint; aider retries\n"
                elif ev.get("type") == "chat":
                    yield f"  {SUM_NAME.get(ev.get('harness'), ev.get('harness')):<12} {SUM_KIND.get(ev.get('kind'), ev.get('kind')):<34} {int(ev.get('in_tok') or 0):>8,} tokens in\n"
                elif ev.get("type") == "end":
                    yield f"  {SUM_NAME.get(ev.get('harness'), ev.get('harness')):<12} chat ended after {ev.get('harness_wall_s')} s; tasks whose tests pass: {ev.get('tasks_passed')} of {ev.get('tasks')}" + (" (stopped at the time limit: NVIDIA's free endpoint was slow or failing)" if ev.get("exit_code") == 124 else "") + "\n"
                elif ev.get("type") == "done": t0 = 0
            if t0 == 0: break
            if i > n0: last_out = time.time()
            elif time.time() - last_out >= 30:   # aider is running tests or waiting on the model: say so, so the stream never looks dead
                yield f"  ... still running ({int(time.time() - t0)} s)\n"; last_out = time.time()
            await asyncio.sleep(1)
        s = LIVE.get(rid)
        if not s: yield "The run is gone from this machine (it restarted?).\n"; return
        rel = sum_relay(s)
        yield "\nBoth chats ended. What the relay counted (no Sentry delay):\n"
        for lane in SUM_LANES:
            x = rel[lane]
            yield f"  {x['name']:<12} {x['calls']} model calls, {int(x.get('in_tok') or 0):,} tokens in; {x['summary_calls']} chat summaries ({x['summary_in_tok']:,} tokens in), {x['commit_calls']} commit messages; tasks passing {x.get('tasks_passed')} of {x.get('tasks')}\n"
        yield "\nWaiting for Sentry (spans take one to five minutes to become searchable)...\n"
        t1 = time.time()
        while time.time() - t1 < 420:
            sen = s.get("sentry") or {}
            if not sen.get("pending", True) or not SENTRY_READ_TOKEN: break
            await asyncio.sleep(5)
            if int(time.time() - t1) % 30 < 5: yield f"  ... {int(time.time() - t1)} s: {sen.get('note') or 'reading'}\n"
        failed = sum(1 for e in s["events"] if e.get("type") == "chat" and (e.get("status") not in (None, 200) or not e.get("in_tok")))
        timed_out = any(e.get("type") == "end" and e.get("exit_code") == 124 for e in s["events"])
        ok = not failed and not timed_out and all(rel[l]["summary_calls"] for l in SUM_LANES)
        out = sum_text(rid, s.get("sentry"), rel, fair=ok)
        if ok:
            try: LAST_SUM.write_text(f"(check {rid}, finished {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())})\n" + out)
            except OSError: pass
        if not ok: yield "\nNot a fair comparison this time: " + (f"{failed} model calls failed or came back empty on NVIDIA's free endpoint" if failed else "a lane was stopped at the time limit" if timed_out else "a lane made no summary call") + ", so read the numbers below with that in mind."
        yield "\n" + out
        if not ok and SENTRY_READ_TOKEN:
            try:
                tot, best, n, clean = await sum_all()
                yield "\n" + sum_all_text(tot, best, n, clean)
            except Exception as e:
                yield f"\n(Could not read the earlier checks from Sentry: {e})\n"
        if not ok and LAST_SUM.exists():
            yield "\nThe last check on this machine that finished cleanly, as it printed then:\n\n" + LAST_SUM.read_text()
    return StreamingResponse(gen(), media_type="text/plain; charset=utf-8", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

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
    fresh = any(e.get("trace_id") == tid for st in LIVE.values() for e in st.get("events", []))   # only a trace this machine just ran can still be on its way into Sentry
    if code == 404 and re.fullmatch(r"[0-9a-f]{32}", tid) and fresh and time.time() - first < 600:   # a valid id Sentry has not indexed yet (a run that just ended)
        return HTMLResponse("<!doctype html><meta charset=utf-8><meta http-equiv=refresh content=20><title>Not in Sentry yet</title><body style='font:16px system-ui;max-width:40em;margin:3em auto'><h1>Sentry has no spans for this trace yet</h1><p>A run that just ended can take a few minutes to become searchable in Sentry. This page reloads every 20 seconds.</p><p><a href='../'>Home page</a> · <a href='../verify'>/verify</a></p>", status_code=202)
    if code == 404 and re.fullmatch(r"[0-9a-f]{32}", tid): return HTMLResponse("<!doctype html><meta charset=utf-8><title>No such trace</title><body style='font:16px system-ui;max-width:40em;margin:3em auto'><h1>Sentry has no spans under this id yet</h1><p>A run that just ended can take a few minutes to become searchable in Sentry: reload in a minute. If it still shows nothing after ten minutes, it is not a trace of this project. Open a trace from <a href='../'>the home page</a> or <a href='../verify'>/verify</a>.</p>", status_code=404)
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
    spans_ = j.get("spans") or []
    if any(s.get("relay.call_kind") for s in spans_): h1, src_ = "The spans the relay sent to Sentry for one run", "<p>Recorded by the relay between aider and the model, with each call's token counts as the API returned them. The same run also has an in-process trace from sentry_aider.py inside aider; the two count the quit-time summary calls differently (aider issue #3700).</p>"
    elif any(s.get("aider.call_kind") for s in spans_): h1, src_ = "The spans sentry_aider.py sent to Sentry from inside aider", "<p>Recorded in process by sentry_aider.py (Sentry's LiteLLM integration plus aider's own steps). Calls aider makes after logging has shut down, at quit (aider issue #3700), reach Sentry without token counts.</p>"
    else: h1, src_ = "The spans Sentry stored for one run", ""
    head = (f"<p>{hid} hidden {'call' if hid == 1 else 'calls'} (in red, marked hidden) carried {hin:,} of {tin:,} input tokens" + (f", and {hz} more hidden {'call has' if hz == 1 else 'calls have'} no token count on the span (rate-limited away, or answered at quit after logging had shut down, as in aider issue #3700)" if hz else "") + "." + (f" Sentry priced the model calls at ${cost:.4f}, ${hcost:.4f} of it in hidden calls." if cost else "") + "</p>" if rows else
            f"<p>{_h(j.get('error') or j.get('note') or 'No spans.')}</p>")
    tiles = ("<div class=tiles>" + f"<div><b class=red>{hid + hz}</b><span>hidden model {'call' if hid + hz == 1 else 'calls'}</span></div><div><b>{hin:,}</b><span>of {tin:,} input tokens in them</span></div>"
             + (f"<div><b>${cost:.2f}</b><span>Sentry's cost, ${hcost:.2f} hidden</span></div>" if cost >= 0.01 else (f"<div><b>${cost:.4f}</b><span>Sentry's cost, ${hcost:.4f} hidden</span></div>" if cost else "")) + "</div>") if rows else ""
    errs = j.get("errors") or []
    head += ("<p class=errs><b>Errors Sentry filed on this trace:</b> " + "; ".join(f"{_h(e['title'])} ({_h(e['issue'])}, {e['events']} {'event' if e['events'] == 1 else 'events'})" for e in errs) + "</p>") if errs else ""
    body = (f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Trace {_h(tid)} · Unseen calls</title>"
            "<link rel=stylesheet href='../style.css'><style>h1{font-size:clamp(1.6rem,3.4vw,2.4rem)}.tl{word-break:break-all}td:nth-child(4),td:nth-child(5){text-align:right}td:nth-child(2),th:nth-child(2),td:nth-child(3),th:nth-child(3){text-align:left}.tiles{display:flex;flex-wrap:wrap;gap:10px 28px;margin:18px 0 8px}.tiles div{display:flex;flex-direction:column}.tiles b{font:600 1.9rem/1.1 var(--cond)}.tiles span{font-size:.82rem;color:var(--ink-2)}.tid{font:400 .8rem var(--mono);color:var(--ink-2)}@media(max-width:600px){th:first-child,td:first-child{display:none}.tl{word-break:normal;overflow-wrap:anywhere}}</style>"
            f"<main><p><a href='../'>Unseen calls</a></p><h1>{_h(h1)}</h1><p class=tid>Sentry trace {_h(tid)}</p>{src_}{tiles}{head}"
            "<div class=tbl-wrap><table><thead><tr><th>op</th><th>name</th><th>call kind</th><th>tokens in</th><th>tokens out</th><th>status</th></tr></thead><tbody>" + "".join(rows) +
            f"</tbody></table></div><footer><p>Read live from Sentry's API ({_h(j.get('source', 'Sentry'))}). <a href='../api/trace/{_h(tid)}'>Same data as JSON</a>.</p></footer></main>")
    return HTMLResponse(body, status_code=code if code != 200 else 200)

app = Starlette(routes=[Route("/api/live", start, methods=["POST"]), Route("/api/live/{rid}", events), Route("/healthz", health), Route("/api/trace/{tid}", trace), Route("/api/inside/{rid}", inside), Route("/trace/{tid}", trace_page), Route("/verify", verify_page), Route("/api/verify", verify_page), Route("/verify/live", verify_live), Route("/verify/summaries", verify_summaries), Route("/api/summaries/{rid}", summaries_api),
                        *relay.app.routes, Mount("/", StaticFiles(directory=HERE / "static", html=True))],
                middleware=[Middleware(LocalOnly)])
