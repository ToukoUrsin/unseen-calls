"""Counting relay for Anthropic's Messages API: the control run for the Haiku session study.
aider uses its native Anthropic route (model anthropic/claude-haiku-4-5, litellm's anthropic provider, the name aider has a
price for). This relay reads the usage that comes back on every call (streamed or not) and sends each call to Sentry as a
gen_ai.chat span, tagged with the same call kinds as relay.py. Nothing in the request or reply is changed.
The gateway used for the study adds a short preamble of its own to every request (a one-word prompt comes back billed as
101 input tokens), so in_tok is slightly above what aider itself sent.

Base URL per chat: http://127.0.0.1:18978/a/<lane>/<chat>  (litellm appends /v1/messages); POST /end/<lane>/<chat> closes it.
Env: FORCE_MODEL (optional dated model id), UPSTREAM (default https://api.anthropic.com/v1), UPSTREAM_KEY or ANTHROPIC_API_KEY, SENTRY_DSN, SENTRY_ENV (default sessions-haiku-direct), RELAY_LOG.
"""
import json, os, re, time, uuid, datetime as dt
import httpx, sentry_sdk
from starlette.applications import Starlette
from starlette.responses import JSONResponse, StreamingResponse, Response
from starlette.routing import Route

UP = os.environ.get("UPSTREAM", "https://api.anthropic.com/v1").rstrip("/") + "/messages"
KEY = os.environ.get("UPSTREAM_KEY") or os.environ["ANTHROPIC_API_KEY"]
LOG = open(os.environ.get("RELAY_LOG", "anthropic_relay.jsonl"), "a")
sentry_sdk.init(dsn=os.environ["SENTRY_DSN"], traces_sample_rate=1.0, environment=os.environ.get("SENTRY_ENV", "sessions-haiku-direct"),
                auto_enabling_integrations=False)
client = httpx.AsyncClient(timeout=httpx.Timeout(600.0, connect=20.0))
HIDDEN = [
    ("summary", re.compile(r"summari[sz]e (this|the) (partial )?conversation|\*Briefly\* summarize|create a summary of the conversation|compact", re.I)),
    ("commit_message", re.compile(r"commit message", re.I)),
    ("title", re.compile(r"title generator|generate a (short )?title|you are a title|create a title|thread title", re.I)),
]
RUNS = {}
FORCE = os.environ.get("FORCE_MODEL")  # the gateway only knows dated ids: claude-haiku-4-5 -> claude-haiku-4-5-20251001

def text_of(c):
    if isinstance(c, list): return " ".join(x.get("text", "") for x in c if isinstance(x, dict))
    return c or ""

def classify(body):
    head = text_of(body.get("system"))[:3000] + "\n"
    for m in body.get("messages", [])[:2]: head += text_of(m.get("content"))[:3000] + "\n"
    for kind, rx in HIDDEN:
        if rx.search(head): return kind
    return "agent_step"

def run_of(lane, chat):
    k = (lane, chat)
    if k not in RUNS:
        txn = sentry_sdk.start_transaction(op="function", name=f"run {lane} {chat}")
        txn.set_tag("harness", lane); txn.set_tag("task", chat)
        ag = txn.start_child(op="gen_ai.invoke_agent", name=f"invoke_agent {lane}")
        conv = f"{lane}:{chat}:{uuid.uuid4().hex[:8]}"
        for a, v in {"gen_ai.operation.name": "invoke_agent", "gen_ai.agent.name": lane, "gen_ai.conversation.id": conv,
                     "gen_ai.system": "anthropic"}.items(): ag.set_data(a, v)
        RUNS[k] = dict(txn=txn, agent=ag, conv=conv, calls=0, in_tok=0, out_tok=0, cache_w=0, cache_r=0, hidden_calls=0,
                       hidden_in=0, hidden_out=0)
    return RUNS[k]

def record(lane, chat, body, kind, u, t0, status):
    r = run_of(lane, chat)
    i, o = u.get("input_tokens", 0) or 0, u.get("output_tokens", 0) or 0
    cw, cr = u.get("cache_creation_input_tokens", 0) or 0, u.get("cache_read_input_tokens", 0) or 0
    t1 = time.time()
    sp = r["agent"].start_child(op="gen_ai.chat", name=f"chat {body.get('model')}", start_timestamp=dt.datetime.fromtimestamp(t0, dt.timezone.utc))
    for a, v in {"gen_ai.operation.name": "chat", "gen_ai.system": "anthropic", "gen_ai.request.model": body.get("model"),
                 "gen_ai.usage.input_tokens": i + cw + cr, "gen_ai.usage.output_tokens": o,
                 "gen_ai.usage.input_tokens.cached": cr, "gen_ai.conversation.id": r["conv"], "relay.call_kind": kind,
                 "relay.user_visible": kind == "agent_step", "relay.stream": bool(body.get("stream"))}.items(): sp.set_data(a, v)
    sp.set_status("ok" if status == 200 else "internal_error")
    sp.finish(end_timestamp=dt.datetime.fromtimestamp(t1, dt.timezone.utc))
    r["calls"] += 1; r["in_tok"] += i; r["out_tok"] += o; r["cache_w"] += cw; r["cache_r"] += cr
    if kind != "agent_step": r["hidden_calls"] += 1; r["hidden_in"] += i + cw + cr; r["hidden_out"] += o
    LOG.write(json.dumps(dict(lane=lane, t=chat, kind=kind, model=body.get("model"), stream=bool(body.get("stream")), status=status,
                              in_tok=i, cache_w=cw, cache_r=cr, out_tok=o, t0=t0, t1=t1)) + "\n"); LOG.flush()

async def messages(request):
    lane, chat = request.path_params["lane"], request.path_params["chat"]
    raw = await request.body(); body = json.loads(raw); kind = classify(body); t0 = time.time()
    if FORCE and body.get("model") != FORCE: body["model"] = FORCE; raw = json.dumps(body).encode()
    hdr = {"x-api-key": KEY, "authorization": "Bearer " + KEY, "content-type": "application/json",
           "anthropic-version": request.headers.get("anthropic-version", "2023-06-01")}
    if request.headers.get("anthropic-beta"): hdr["anthropic-beta"] = request.headers["anthropic-beta"]
    if not body.get("stream"):
        r = await client.post(UP, content=raw, headers=hdr)
        try: u = r.json().get("usage") or {}
        except Exception: u = {}
        record(lane, chat, body, kind, u, t0, r.status_code)
        return Response(r.content, status_code=r.status_code, media_type="application/json")
    req = client.build_request("POST", UP, content=raw, headers=hdr)
    r = await client.send(req, stream=True)
    async def gen():
        u, buf = {}, ""
        try:
            async for chunk in r.aiter_text():
                buf += chunk
                while "\n\n" in buf:
                    ev, buf = buf.split("\n\n", 1)
                    for line in ev.split("\n"):
                        if not line.startswith("data:"): continue
                        try: d = json.loads(line[5:].strip())
                        except Exception: continue
                        if d.get("type") == "message_start": u.update((d.get("message") or {}).get("usage") or {})
                        elif d.get("type") == "message_delta": u.update({k: v for k, v in (d.get("usage") or {}).items() if v is not None})
                    yield ev + "\n\n"
            if buf: yield buf
        finally:
            await r.aclose(); record(lane, chat, body, kind, u, t0, r.status_code)
    return StreamingResponse(gen(), status_code=r.status_code, media_type="text/event-stream")

async def end(request):
    lane, chat = request.path_params["lane"], request.path_params["chat"]
    extra = {}
    try: extra = json.loads(await request.body())
    except Exception: pass
    r = RUNS.pop((lane, chat), None)
    if not r: return JSONResponse(dict(extra, task=chat, error="no calls"))
    r["agent"].finish(); r["txn"].finish()
    out = {k: v for k, v in r.items() if k not in ("txn", "agent")}
    out.update(extra); out["task"] = chat
    return JSONResponse(out)

app = Starlette(routes=[Route("/a/{lane}/{chat}/{rest:path}", messages, methods=["POST"]),
                        Route("/end/{lane}/{chat}", end, methods=["POST"])])
