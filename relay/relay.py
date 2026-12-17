"""unseen-calls relay: an OpenAI-compatible proxy that traces any coding agent ("harness") into Sentry Agent Tracing,
without changing a line of the harness.

Base URL per run: http://127.0.0.1:8787/r/<harness>/<run>/v1 ; POST /end/<harness>/<run> {json} closes the run.
Every request becomes a gen_ai.chat span, every tool call a gen_ai.execute_tool span (matched to its result in the
next request), each run one gen_ai.invoke_agent span with a conversation id. Calls the user never sees in the
harness's own output (history summaries, title generation, ...) are tagged relay.call_kind / relay.user_visible.
Upstream 429s are retried inside the relay (ABSORB_429=1) so rate limits do not decide results; each retry is recorded.
"""
import asyncio, hashlib, json, os, re, time, uuid, datetime as dt
import httpx, sentry_sdk
from starlette.applications import Starlette
from starlette.responses import JSONResponse, StreamingResponse, Response
from starlette.routing import Route

UP = os.environ.get("UPSTREAM", "https://integrate.api.nvidia.com/v1")
KEY = os.environ.get("UPSTREAM_KEY") or os.environ["NVIDIA_API_KEY"]
FORCE_MODEL = os.environ.get("FORCE_MODEL")  # map any harness model name to this
LOG = open(os.environ.get("RELAY_LOG", "relay.jsonl"), "a")
sentry_sdk.init(dsn=os.environ["SENTRY_DSN"], traces_sample_rate=1.0, send_default_pii=True,
                environment=os.environ.get("SENTRY_ENV", "sweep"), max_request_body_size="always",
                auto_enabling_integrations=False)  # no separate http.server/httpx traces: one trace per harness run
client = httpx.AsyncClient(timeout=httpx.Timeout(float(os.environ.get("UPSTREAM_TIMEOUT", "600")), connect=20.0))
SEM = asyncio.Semaphore(int(os.environ.get("UPSTREAM_CONCURRENCY", "3")))
ABSORB_429 = os.environ.get("ABSORB_429", "1") == "1"
MAX_RETRIES = int(os.environ.get("MAX_RETRIES", "12"))
# If the forced model gives no answer headers within PRIMARY_WAIT s (or 429/5xx), the call moves to FALLBACK_MODEL and the
# primary is skipped for PRIMARY_COOLDOWN s. The span records the model that answered (gen_ai.response.model).
FALLBACK_MODEL = os.environ.get("FALLBACK_MODEL")
PRIMARY_WAIT = float(os.environ.get("PRIMARY_WAIT", "30"))
PRIMARY_COOLDOWN = float(os.environ.get("PRIMARY_COOLDOWN", "900"))
PRIMARY_DOWN_UNTIL = 0.0
CALL_WAIT = float(os.environ.get("CALL_WAIT", "420"))   # a call to the run's model with no answer in this long is retried
RUN_MODEL = {}   # live run id -> the model every call of that run uses
RUN_MAX_TOKENS = {}   # live run id -> answer length cap (the summary check: one rambling answer must not hold the one live slot for minutes)
async def pick_run_model(rid):
    """Probe the forced model once (short request) unless it is cooling down; pin the run to whichever answers."""
    if FORCE_MODEL and not FALLBACK_MODEL:   # one model only: a run starts only if it answers a one-word probe now
        body = {"model": FORCE_MODEL, "messages": [{"role": "user", "content": "Reply with: ok"}], "max_tokens": 5}
        if os.environ.get("NO_THINK") == "1": body["chat_template_kwargs"] = {"enable_thinking": False}
        try:
            r = await asyncio.wait_for(client.post(UP + "/chat/completions", json=body,
                                                   headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"}), PRIMARY_WAIT)
            ok = r.status_code == 200
        except Exception:
            ok = False
        RUN_MODEL[rid] = FORCE_MODEL if ok else None
        return RUN_MODEL[rid]
    if FALLBACK_MODEL and FORCE_MODEL and time.time() >= PRIMARY_DOWN_UNTIL:
        body = {"model": FORCE_MODEL, "messages": [{"role": "user", "content": "Reply with: ok"}], "max_tokens": 5}
        if os.environ.get("NO_THINK") == "1": body["chat_template_kwargs"] = {"enable_thinking": False}
        info = {}
        try:
            r = await asyncio.wait_for(client.post(UP + "/chat/completions", json=body,
                                                   headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"}), PRIMARY_WAIT / 2)
            if r.status_code != 200: _to_fallback(body, info, f"HTTP {r.status_code}")
        except Exception:
            _to_fallback(body, info, "no answer")
    if FALLBACK_MODEL and current_model() == FALLBACK_MODEL:   # the primary is down: make sure the fallback answers before a run waits on it
        body = {"model": FALLBACK_MODEL, "messages": [{"role": "user", "content": "Reply with: ok"}], "max_tokens": 5}
        try:
            r = await asyncio.wait_for(client.post(UP + "/chat/completions", json=body,
                                                   headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"}), PRIMARY_WAIT)
            ok = r.status_code == 200
        except Exception:
            ok = False
        if not ok:
            _reset_primary()   # next run probes the primary again
            RUN_MODEL[rid] = None
            return None
    RUN_MODEL[rid] = current_model()
    return RUN_MODEL[rid]
def _reset_primary():
    global PRIMARY_DOWN_UNTIL
    PRIMARY_DOWN_UNTIL = 0
def current_model():
    return FALLBACK_MODEL if (FALLBACK_MODEL and FORCE_MODEL and time.time() < PRIMARY_DOWN_UNTIL) else FORCE_MODEL
def _primary(body):
    return body is not None and FALLBACK_MODEL and FORCE_MODEL and body.get("model") == FORCE_MODEL
def _to_fallback(body, info, why):
    global PRIMARY_DOWN_UNTIL
    PRIMARY_DOWN_UNTIL = time.time() + PRIMARY_COOLDOWN
    body["model"] = FALLBACK_MODEL; info["fallback"] = why

# Calls a harness makes that its user never sees in the terminal. Matched on the system prompt / first message.
HIDDEN = [
    ("summary", re.compile(r"summari[sz]e (this|the) (partial )?conversation|\*Briefly\* summarize|create a summary of the conversation|compact", re.I)),
    ("title", re.compile(r"title generator|generate a (short )?title|you are a title|create a title|thread title", re.I)),
    ("session_name", re.compile(r"(session|conversation) (name|description)|describe this session|short description of the session", re.I)),
    ("commit_message", re.compile(r"commit message", re.I)),
]

def classify(msgs):
    head = ""
    for m in msgs[:2]:
        c = m.get("content")
        if isinstance(c, list): c = " ".join(x.get("text", "") for x in c if isinstance(x, dict))
        head += (c or "")[:3000] + "\n"
    for kind, rx in HIDDEN:
        if rx.search(head): return kind, head[:400]
    return "agent_step", head[:400]

async def upstream(method_post, *a, body=None, wait=None, **kw):
    """Run one upstream request under the concurrency limit, retrying 429/5xx when ABSORB_429. Returns (resp_or_exc, info)."""
    info = dict(attempts=0, r429=0, r5xx=0, queue_s=0.0, backoff_s=0.0)
    tq = time.time()
    async with SEM:
        info["queue_s"] = round(time.time() - tq, 2)
        for i in range(MAX_RETRIES + 1):
            info["attempts"] += 1
            try:
                if _primary(body):
                    r = await asyncio.wait_for(method_post(*a, **kw), wait or PRIMARY_WAIT)
                else:
                    r = await asyncio.wait_for(method_post(*a, **kw), CALL_WAIT)
            except asyncio.TimeoutError as e:
                if _primary(body):
                    _to_fallback(body, info, f"no answer in {wait or PRIMARY_WAIT:.0f} s"); continue
                if i < MAX_RETRIES and ABSORB_429:
                    d = min(60, 2 * 2 ** i); info["backoff_s"] += d; await asyncio.sleep(d); continue
                return e, info
            except Exception as e:
                if i < MAX_RETRIES and ABSORB_429:
                    d = min(60, 2 * 2 ** i); info["backoff_s"] += d; await asyncio.sleep(d); continue
                return e, info
            if r.status_code == 429 and _primary(body) and info.get("p429", 0) < 3:   # a rate limit on the run's own model: wait and ask it again, don't switch models over it
                try: await r.aclose()
                except Exception: pass
                info["p429"] = info.get("p429", 0) + 1; info["r429"] += 1
                ra = r.headers.get("retry-after")
                d = float(ra) if ra and ra.replace('.', '', 1).isdigit() else 5 * 2 ** (info["p429"] - 1)
                info["backoff_s"] += d; await asyncio.sleep(min(d, 30)); continue
            if (r.status_code == 429 or r.status_code >= 500) and _primary(body):
                try: await r.aclose()
                except Exception: pass
                _to_fallback(body, info, f"HTTP {r.status_code}"); continue
            if r.status_code == 429 or r.status_code >= 500:
                if r.status_code == 429: info["r429"] += 1
                else: info["r5xx"] += 1
                if ABSORB_429 and i < MAX_RETRIES:
                    ra = r.headers.get("retry-after")
                    d = float(ra) if ra and ra.replace('.', '', 1).isdigit() else min(60, 2 * 2 ** i)
                    info["backoff_s"] += d; await asyncio.sleep(d); continue
            return r, info
    return r, info
RUNS = {}

def now(): return dt.datetime.now(dt.timezone.utc)
def J(x, n=20000):
    s = x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + "...[cut %d chars]" % (len(s) - n)

class Run:
    def __init__(self, harness, task):
        self.harness, self.task = harness, task
        self.conv = f"{harness}:{task}:{uuid.uuid4().hex[:8]}"
        self.txn = sentry_sdk.start_transaction(op="function", name=f"run {harness} {task}")
        self.txn.set_tag("harness", harness); self.txn.set_tag("task", task)
        self.agent = self.txn.start_child(op="gen_ai.invoke_agent", name=f"invoke_agent {harness}")
        for k, v in {"gen_ai.operation.name": "invoke_agent", "gen_ai.agent.name": harness,
                     "gen_ai.conversation.id": self.conv, "gen_ai.system": "openai"}.items():
            self.agent.set_data(k, v)
        self.n = 0; self.pending = {}; self.hashes = {}; self.prev_msgs = None
        self.stats = dict(calls=0, in_tok=0, out_tok=0, cached_tok=0, first_in_tok=None, tool_calls=0, bad_tool_calls=0,
                          tool_errors=0, upstream_errors=0, retries=0, schema_chars_total=0, llm_s=0.0, first_tools=0,
                          first_system_chars=0, first_user_chars=0, empty_responses=0)
        self.t0 = time.time()

LISTENERS = {}  # (harness, run) -> asyncio.Queue, used by the live web demo to stream spans as they land

def emit(run, ev):
    q = LISTENERS.get((run.harness, run.task))
    if q is not None:
        ev = dict(ev, harness=run.harness, run=run.task, conv=run.conv)
        try: q.put_nowait(ev)
        except Exception: pass

def get_run(h, t):
    k = (h, t)
    if k not in RUNS: RUNS[k] = Run(h, t)
    return RUNS[k]

def otel_messages(msgs):
    """OpenAI chat messages -> OTel GenAI parts format (what Sentry's Conversations view renders)."""
    out = []
    for m in msgs:
        role, parts, c = m.get("role"), [], m.get("content")
        if isinstance(c, list): c = " ".join(x.get("text", "") for x in c if isinstance(x, dict))
        if role == "tool":
            parts.append({"type": "tool_call_response", "id": m.get("tool_call_id"), "response": (c or "")[:4000]})
        else:
            if c: parts.append({"type": "text", "content": c[:6000]})
            for tc in m.get("tool_calls") or []:
                f = tc.get("function") or {}
                parts.append({"type": "tool_call", "id": tc.get("id"), "name": f.get("name"), "arguments": (f.get("arguments") or "")[:2000]})
        out.append({"role": role, "parts": parts})
    return out

from toolerr import tool_error_kind

def on_request(run, body, t_req):
    msgs = body.get("messages", []); tools = body.get("tools") or []
    # tool results arriving = the harness executed the tool between our response and this request
    for m in msgs:
        if m.get("role") == "tool" and m.get("tool_call_id") in run.pending:
            name, args, t_ret, bad = run.pending.pop(m["tool_call_id"])
            out = m.get("content"); out_s = out if isinstance(out, str) else json.dumps(out)
            sp = run.agent.start_child(op="gen_ai.execute_tool", name=f"execute_tool {name}",
                                       start_timestamp=dt.datetime.fromtimestamp(t_ret, dt.timezone.utc))
            for k, v in {"gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": name, "gen_ai.tool.type": "function",
                         "gen_ai.tool.input": J(args, 8000), "gen_ai.tool.output": J(out_s, 8000),
                         "gen_ai.conversation.id": run.conv, "relay.tool_output_chars": len(out_s)}.items():
                sp.set_data(k, v)
            kind = tool_error_kind(out_s, bad)
            if kind:
                sp.set_data("relay.tool_error_kind", kind); sp.set_status("internal_error"); run.stats["tool_errors"] += 1
            else: sp.set_status("ok")
            sp.finish(end_timestamp=dt.datetime.fromtimestamp(t_req, dt.timezone.utc))
            LOG.write(json.dumps(dict(h=run.harness, t=run.task, tool=name, t0=t_ret, t1=t_req, args=J(args, 400),
                                      out_chars=len(out_s), out_head=out_s[:300], error=bool(kind))) + "\n")
            emit(run, dict(type="tool", tool=name, t0=t_ret, t1=t_req, error=bool(kind)))
    run.pending.clear()

def analyse_tool_calls(body, tcs):
    names = {t.get("function", {}).get("name") for t in (body.get("tools") or [])}
    out = []
    for tc in tcs:
        f = tc.get("function", {}); name = f.get("name"); args = f.get("arguments") or ""
        bad = None
        try: json.loads(args) if args.strip() else {}
        except Exception: bad = "arguments not valid JSON"
        if names and name not in names: bad = (bad + "; " if bad else "") + f"unknown tool {name!r}"
        out.append((tc.get("id"), name, args, bad))
    return out

async def chat(request):
    h, t = request.path_params["h"], request.path_params["t"]
    raw = await request.body(); body = json.loads(raw)
    run = get_run(h, t); t_req = time.time(); on_request(run, body, t_req)
    run.n += 1; run.stats["calls"] += 1
    asked_model = body.get("model"); model = RUN_MODEL.get(t) or current_model() or asked_model; body["model"] = model
    if t in RUN_MODEL and h == "bare": body.setdefault("max_tokens", 6000)
    if t in RUN_MAX_TOKENS: body.setdefault("max_tokens", RUN_MAX_TOKENS[t])   # live demo: a single answer, so a rambling free model can't hold the one live slot for minutes
    if os.environ.get("NO_THINK") == "1":   # live demo: Nemotron answers in seconds with its reasoning switched off (recorded runs kept it on)
        body.setdefault("chat_template_kwargs", {})["enable_thinking"] = False
    msgs = body.get("messages", []); tools = body.get("tools") or []
    schema_chars = len(json.dumps(tools)) if tools else 0
    sys_chars = sum(len(m["content"]) if isinstance(m.get("content"), str) else len(json.dumps(m.get("content")))
                    for m in msgs if m.get("role") in ("system", "developer"))
    user_chars = sum(len(m["content"]) if isinstance(m.get("content"), str) else len(json.dumps(m.get("content")))
                     for m in msgs if m.get("role") == "user")
    hsh = hashlib.sha1(json.dumps(msgs, sort_keys=True).encode()).hexdigest()
    retry = hsh in run.hashes; run.hashes[hsh] = run.n
    if retry: run.stats["retries"] += 1
    run.stats["schema_chars_total"] += schema_chars
    if run.n == 1:
        run.stats["first_tools"] = len(tools); run.stats["first_system_chars"] = sys_chars; run.stats["first_user_chars"] = user_chars
    kind, head = classify(msgs)
    stream = bool(body.get("stream"))
    if stream:
        so = body.get("stream_options") or {}; so["include_usage"] = True; body["stream_options"] = so
    sp = run.agent.start_child(op="gen_ai.chat", name=f"chat {model}" if kind == "agent_step" else f"chat {model} · {kind.replace('_', ' ')}, not shown to user")
    for k, v in {"gen_ai.operation.name": "chat", "gen_ai.system": "openai", "gen_ai.request.model": model,
                 "gen_ai.conversation.id": run.conv, "gen_ai.agent.name": h,
                 "gen_ai.request.messages": J(msgs[-6:], 12000), "gen_ai.input.messages": J(otel_messages(msgs[-8:]), 30000), "gen_ai.request.available_tools": J([x.get("function", {}).get("name") for x in tools], 4000),
                 "gen_ai.request.max_tokens": body.get("max_tokens") or body.get("max_completion_tokens"),
                 "gen_ai.request.temperature": body.get("temperature"),
                 "relay.step": run.n, "relay.messages_count": len(msgs), "relay.tools_count": len(tools),
                 "relay.tools_schema_chars": schema_chars, "relay.system_chars": sys_chars, "relay.request_bytes": len(raw),
                 "relay.stream": stream, "relay.identical_resend": retry, "relay.asked_model": asked_model,
                 "relay.call_kind": kind, "relay.user_visible": kind == "agent_step", "relay.prompt_head": head[:300]}.items():
        if v is not None: sp.set_data(k, v)
    hdr = {"Authorization": "Bearer " + KEY, "Content-Type": "application/json"}
    rec = dict(h=h, t=t, step=run.n, t_req=t_req, kind=kind, head=head[:300], msgs=len(msgs), tools=len(tools), schema_chars=schema_chars,
               sys_chars=sys_chars, user_chars=user_chars, req_bytes=len(raw), stream=stream, retry=retry)

    up = {}

    def finish(status, j_usage, content, tcs, err=None, finish_reason=None):
        t_end = time.time(); run.stats["llm_s"] += t_end - t_req
        u = j_usage or {}
        it, ot = u.get("prompt_tokens") or 0, u.get("completion_tokens") or 0
        ct = ((u.get("prompt_tokens_details") or {}).get("cached_tokens")) or 0
        rt = ((u.get("completion_tokens_details") or {}).get("reasoning_tokens")) or 0
        run.stats["in_tok"] += it; run.stats["out_tok"] += ot; run.stats["cached_tok"] += ct
        if run.stats["first_in_tok"] is None and it: run.stats["first_in_tok"] = it
        sp.set_data("gen_ai.usage.input_tokens", it); sp.set_data("gen_ai.usage.output_tokens", ot)
        sp.set_data("gen_ai.usage.input_tokens.cached", ct); sp.set_data("gen_ai.usage.output_tokens.reasoning", rt)
        sp.set_data("gen_ai.usage.total_tokens", it + ot); sp.set_data("gen_ai.response.model", body.get("model") or model)
        if up.get("fallback"):
            sp.set_data("relay.fallback", up["fallback"]); sp.set_data("relay.fallback_model", body.get("model"))
            if t in RUN_MODEL: RUN_MODEL[t] = body.get("model")   # the rest of this run stays on the model that answered
            try: sp.description = sp.description.replace("chat " + model, "chat " + body.get("model"), 1)
            except Exception: pass
        if content: sp.set_data("gen_ai.response.text", J(content, 12000))
        parts = ([{"type": "text", "content": (content or "")[:8000]}] if content else []) + \
                [{"type": "tool_call", "id": x.get("id"), "name": (x.get("function") or {}).get("name"), "arguments": ((x.get("function") or {}).get("arguments") or "")[:2000]} for x in (tcs or [])]
        sp.set_data("gen_ai.output.messages", J([{"role": "assistant", "parts": parts, "finish_reason": finish_reason or ("tool_call" if tcs else "stop")}], 20000))
        if finish_reason: sp.set_data("gen_ai.response.finish_reasons", finish_reason)
        bad_list = []
        if tcs:
            sp.set_data("gen_ai.response.tool_calls", J(tcs, 8000))
            for (cid, name, args, bad) in analyse_tool_calls(body, tcs):
                run.stats["tool_calls"] += 1
                if bad: run.stats["bad_tool_calls"] += 1; bad_list.append(f"{name}: {bad}")
                if cid: run.pending[cid] = (name, args, t_end, bad)
        if not content and not tcs and not err: run.stats["empty_responses"] += 1; sp.set_data("relay.empty_response", True)
        if bad_list: sp.set_data("relay.bad_tool_calls", bad_list); sp.set_status("invalid_argument")
        if err:
            run.stats["upstream_errors"] += 1; sp.set_data("relay.upstream_error", J(err, 2000)); sp.set_status("internal_error")
        elif not bad_list: sp.set_status("ok")
        sp.set_data("http.response.status_code", status)
        sp.finish()
        sp.set_data("relay.upstream_attempts", up.get("attempts", 0)); sp.set_data("relay.upstream_429", up.get("r429", 0))
        sp.set_data("relay.upstream_5xx", up.get("r5xx", 0)); sp.set_data("relay.queue_s", up.get("queue_s", 0)); sp.set_data("relay.backoff_s", up.get("backoff_s", 0))
        run.stats["upstream_429"] = run.stats.get("upstream_429", 0) + up.get("r429", 0)
        run.stats["queue_s"] = round(run.stats.get("queue_s", 0) + up.get("queue_s", 0) + up.get("backoff_s", 0), 2)
        if kind != "agent_step":
            run.stats["hidden_calls"] = run.stats.get("hidden_calls", 0) + 1
            run.stats["hidden_in_tok"] = run.stats.get("hidden_in_tok", 0) + it
            run.stats["hidden_out_tok"] = run.stats.get("hidden_out_tok", 0) + ot
        rec.update(status=status, up=up, in_tok=it, out_tok=ot, cached=ct, reasoning=rt, s=round(t_end - t_req, 2),
                   n_tool_calls=len(tcs or []), bad=bad_list, err=(str(err)[:300] if err else None),
                   content_chars=len(content or ""), tool_names=[(x.get("function") or {}).get("name") for x in (tcs or [])])
        LOG.write(json.dumps(rec) + "\n"); LOG.flush()
        emit(run, dict(type="chat", step=run.n, kind=kind, t0=t_req, t1=t_end, in_tok=it, out_tok=ot, status=status,
                       r429=up.get("r429", 0), model=body.get("model"), fallback=up.get("fallback"), tools=[(x.get("function") or {}).get("name") for x in (tcs or [])],
                       text=(content or "")[:400], head=head[:400], tools_offered=len(tools), schema=schema_chars))

    if not stream:
        r, info = await upstream(client.post, UP + "/chat/completions", json=body, headers=hdr, body=body, wait=(CALL_WAIT if t in RUN_MODEL else 3 * PRIMARY_WAIT)); up.update(info)   # a live run stays on one model: a slow answer is waited for, not sent to a bigger model, so both lanes compare like with like
        if isinstance(r, Exception):
            finish(599, None, None, None, err=repr(r)); return JSONResponse({"error": {"message": repr(r)}}, status_code=502)
        if r.status_code != 200:
            finish(r.status_code, None, None, None, err=r.text); return Response(r.content, status_code=r.status_code, media_type="application/json")
        j = r.json(); ch = (j.get("choices") or [{}])[0]; m = ch.get("message") or {}
        finish(200, j.get("usage"), m.get("content"), m.get("tool_calls"), finish_reason=ch.get("finish_reason"))
        return JSONResponse(j)

    async def gen():
        content, tcs, usage, status, err, fr = [], {}, None, 200, None, None
        try:
            async def opener():
                req = client.build_request("POST", UP + "/chat/completions", json=body, headers=hdr)
                rr = await client.send(req, stream=True)
                if rr.status_code != 200:
                    await rr.aread(); await rr.aclose()
                return rr
            r, info = await upstream(opener, body=body); up.update(info)
            if isinstance(r, Exception): raise r
            try:
                status = r.status_code
                if status != 200:
                    txt = r.content.decode(errors="replace"); err = txt
                    yield ("data: " + json.dumps({"error": {"message": txt[:500], "code": status}}) + "\n\n").encode()
                    return
                async for line in r.aiter_lines():
                    if line.startswith("data:"):
                        d = line[5:].strip()
                        if d and d != "[DONE]":
                            try:
                                c = json.loads(d)
                                if c.get("usage"): usage = c["usage"]
                                for chn in c.get("choices") or []:
                                    de = chn.get("delta") or {}
                                    if chn.get("finish_reason"): fr = chn["finish_reason"]
                                    if de.get("content"): content.append(de["content"])
                                    for tc in de.get("tool_calls") or []:
                                        i = tc.get("index", 0); cur = tcs.setdefault(i, {"id": None, "type": "function", "function": {"name": "", "arguments": ""}})
                                        if tc.get("id"): cur["id"] = tc["id"]
                                        f = tc.get("function") or {}
                                        if f.get("name"): cur["function"]["name"] += f["name"]
                                        if f.get("arguments"): cur["function"]["arguments"] += f["arguments"]
                            except Exception:
                                pass
                    yield (line + "\n").encode()
            finally:
                await r.aclose()
        except Exception as e:
            err = repr(e)
        finally:
            finish(status, usage, "".join(content), [tcs[i] for i in sorted(tcs)] or None, err=err, finish_reason=fr)
    return StreamingResponse(gen(), media_type="text/event-stream")

async def models(request):
    return JSONResponse({"object": "list", "data": [{"id": FORCE_MODEL or "model", "object": "model", "owned_by": "relay"}]})

async def end(request):
    h, t = request.path_params["h"], request.path_params["t"]
    info = json.loads((await request.body()) or b"{}")
    run = RUNS.pop((h, t), None)
    if not run: return JSONResponse({"error": "no run"}, status_code=404)
    st = dict(run.stats); st["wall_s"] = round(time.time() - run.t0, 1); st.update(info)
    # what the harness printed to its user ("Tokens: 5.0k sent, 781 received"), as numbers: Sentry scrubs the raw string
    k = lambda x: float(x[:-1]) * 1000 if x.endswith("k") else float(x)
    said = re.findall(r"([0-9.]+k?) sent, ([0-9.]+k?) received", st.get("self_report") or "")
    if said: st["said_sent"] = sum(k(a) for a, _ in said); st["said_received"] = sum(k(b) for _, b in said); st["said_lines"] = len(said)
    for k, v in st.items():
        run.agent.set_data("relay." + k, v if isinstance(v, (int, float, str, bool)) else json.dumps(v))
    run.agent.set_data("gen_ai.usage.input_tokens", st["in_tok"]); run.agent.set_data("gen_ai.usage.output_tokens", st["out_tok"])
    run.agent.set_data("gen_ai.usage.total_tokens", st["in_tok"] + st["out_tok"])
    run.txn.set_tag("lane", h); run.txn.set_tag("run", t)
    passed = info.get("passed")
    run.txn.set_tag("result", "pass" if passed else "fail")
    # failing tests are the agent's result, not an agent error: the span only goes red when the agent itself crashed or timed out
    run.agent.set_status("internal_error" if info.get("exit_code") not in (0, None) else "ok")
    run.agent.finish(); run.txn.finish()
    trace = run.txn.trace_id
    st.update(trace_id=trace, conv=run.conv, harness=h, task=t)
    LOG.write(json.dumps({"END": st}) + "\n"); LOG.flush()
    emit(run, dict(type="end", **{k: v for k, v in st.items() if isinstance(v, (int, float, str, bool)) or v is None}))
    await asyncio.to_thread(sentry_sdk.flush, 10)
    return JSONResponse(st)

app = Starlette(routes=[
    Route("/r/{h}/{t}/v1/chat/completions", chat, methods=["POST"]),
    Route("/r/{h}/{t}/chat/completions", chat, methods=["POST"]),
    Route("/r/{h}/{t}/v1/models", models), Route("/r/{h}/{t}/models", models),
    Route("/end/{h}/{t}", end, methods=["POST"]),
])
