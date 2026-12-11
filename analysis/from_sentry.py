"""Rebuild a sweep's results.jsonl + relay.jsonl from Sentry itself (the spans the relay sent), so Sentry is the record.
Usage: SENTRY_AUTH_TOKEN=... python3 analysis/from_sentry.py ENVIRONMENT OUT_DIR [--org touko-ursin] [--period 14d]
Writes the same shapes the relay writes locally, so analyse.py and export_web.py run on either.
"""
import json, os, re, sys, urllib.parse, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "relay"))
from toolerr import tool_error_kind  # the same check the relay uses now; spans sent before it carry the old keyword guess

ORG = "touko-ursin"; PERIOD = "14d"
args = sys.argv[1:]
if "--org" in args: i = args.index("--org"); ORG = args[i + 1]; del args[i:i + 2]
if "--period" in args: i = args.index("--period"); PERIOD = args[i + 1]; del args[i:i + 2]
ENV, OUT = args[0], args[1]
TOK = os.environ["SENTRY_AUTH_TOKEN"]

def q(query, fields):
    rows, cursor = [], None
    while True:
        p = [("dataset", "spans"), ("sampling", "HIGHEST_ACCURACY"), ("statsPeriod", PERIOD), ("query", query), ("per_page", "100"), ("sort", "precise.start_ts")]
        p += [("field", f) for f in fields] + ([("cursor", cursor)] if cursor else [])
        req = urllib.request.Request(f"https://sentry.io/api/0/organizations/{ORG}/events/?" + urllib.parse.urlencode(p),
                                     headers={"Authorization": "Bearer " + TOK})
        with urllib.request.urlopen(req, timeout=60) as r:
            j = json.load(r); link = r.headers.get("Link", "")
        rows += j.get("data", [])
        m = re.search(r'rel="next"; results="true"; cursor="([^"]+)"', link)
        if not m: return rows
        cursor = m.group(1)

N = lambda k: f"tags[{k},number]"
B = lambda k: f"tags[{k},boolean]"
S = lambda k: f"tags[{k}]"
RUN_NUM = ["calls", "in_tok", "out_tok", "cached_tok", "first_in_tok", "tool_calls", "bad_tool_calls", "tool_errors", "upstream_errors",
           "retries", "schema_chars_total", "llm_s", "first_tools", "first_system_chars", "first_user_chars", "empty_responses",
           "upstream_429", "queue_s", "hidden_calls", "hidden_in_tok", "hidden_out_tok", "wall_s", "tests_passed", "tests_failed",
           "exit_code", "harness_wall_s", "rep", "said_sent", "said_received"]
runs = q(f"span.op:gen_ai.invoke_agent environment:{ENV}",
         ["trace", "precise.start_ts", S("gen_ai.agent.name"), S("gen_ai.conversation.id"), S("relay.task"), S("relay.self_report"),
          B("relay.passed"), B("relay.test_file_modified")] + [N("relay." + k) for k in RUN_NUM])
chats = q(f"span.op:gen_ai.chat environment:{ENV}",
          ["trace", "precise.start_ts", "precise.finish_ts", "span.status", S("gen_ai.agent.name"), S("relay.call_kind"), S("relay.prompt_head"),
           S("gen_ai.response.tool_calls"), S("relay.bad_tool_calls"), S("relay.upstream_error"), S("gen_ai.input.messages")] +
          [N(k) for k in ["gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens", "gen_ai.usage.input_tokens.cached",
                          "gen_ai.usage.output_tokens.reasoning", "relay.step", "relay.tools_count", "relay.tools_schema_chars",
                          "relay.queue_s", "relay.backoff_s", "relay.upstream_429", "relay.upstream_attempts", "relay.messages_count"]])
tools = q(f"span.op:gen_ai.execute_tool environment:{ENV}",
          ["trace", "precise.start_ts", "precise.finish_ts", "span.status", S("gen_ai.tool.name"), S("gen_ai.tool.input"), S("gen_ai.tool.output"), N("relay.tool_output_chars")])
by_trace = {}

def pasted_pages(m):
    """aider pastes a fetched web page into the prompt as "Here is the content of URL:". The span keeps the first 20,000
    characters of the input and notes how many it cut, so the URLs listed are the ones inside that window."""
    m = m or ""
    cut = re.search(r"\.\.\.\[cut (\d+) chars\]$", m)
    total = len(m) - (len(cut.group(0)) if cut else 0) + (int(cut.group(1)) if cut else 0)
    urls = re.findall(r"Here is the content of (\S+?):?\\n", m)
    i = m.find("Here is the content of ")
    return dict(prompt_chars=total, pasted=urls, paste_excerpt=(m[i:i + 700].replace("\\n", "\n") if i >= 0 else ""))
seen = set()
os.makedirs(OUT, exist_ok=True)
with open(OUT + "/results.jsonl", "w") as f:
    for r in sorted(runs, key=lambda r: r["precise.start_ts"] or 0):
        h = r[S("gen_ai.agent.name")]; task = r[S("relay.task")]; rep = r[N("relay.rep")]
        rec = {k: r[N("relay." + k)] for k in RUN_NUM}
        # the same lane/task/rep run twice (two sweep jobs overlapped after a restart): both are real runs of the same
        # setup, so the later one becomes the next repetition instead of overwriting the first
        tb = str(task).rsplit(".", 1)[0]
        while (h, tb, int(rec["rep"] or 1)) in seen: rec["rep"] = int(rec["rep"] or 1) + 1
        seen.add((h, tb, int(rec["rep"] or 1)))
        # Sentry returns 0 for a number tag the span never had; a real aider run never says "0 sent", so 0 means "not recorded"
        # (runs from before the relay parsed the harness's own token line)
        if not rec.get("said_sent"): rec["said_sent"] = rec["said_received"] = None
        for k in ("calls", "in_tok", "out_tok", "tests_passed", "tests_failed", "exit_code", "harness_wall_s", "rep", "hidden_calls", "hidden_in_tok", "tool_calls", "tool_errors", "bad_tool_calls", "upstream_429"):
            if rec.get(k) is not None: rec[k] = int(rec[k])
            elif k.startswith("hidden") or k in ("upstream_429",): rec[k] = 0
        rec.update(passed=bool(r[B("relay.passed")]), test_file_modified=bool(r[B("relay.test_file_modified")]), task=task,
                   self_report=(f"Tokens: {rec['said_sent']:.0f} sent, {rec['said_received'] or 0:.0f} received" if rec.get("said_sent") else ""), trace_id=r["trace"], conv=r[S("gen_ai.conversation.id")], harness=h)
        by_trace[r["trace"]] = (h, f"{task}.{rec['rep']}")
        f.write(json.dumps(rec) + "\n")
with open(OUT + "/relay.jsonl", "w") as f:
    for c in chats:
        if c["trace"] not in by_trace: continue  # run never ended (killed); its record is incomplete
        h, t = by_trace[c["trace"]]
        tcs = c[S("gen_ai.response.tool_calls")]
        try: names = [x.get("function", {}).get("name") for x in json.loads(tcs)] if tcs else []
        except Exception: names = re.findall(r'"name": "([^"]+)"', tcs or "")
        up = dict(attempts=int(c[N("relay.upstream_attempts")] or 0), r429=int(c[N("relay.upstream_429")] or 0),
                  queue_s=c[N("relay.queue_s")] or 0, backoff_s=c[N("relay.backoff_s")] or 0)
        bad = c[S("relay.bad_tool_calls")]
        f.write(json.dumps(dict(h=h, t=t, step=int(c[N("relay.step")] or 0), t_req=c["precise.start_ts"], kind=c[S("relay.call_kind")] or "agent_step",
                                head=c[S("relay.prompt_head")] or "", msgs=int(c[N("relay.messages_count")] or 0), tools=int(c[N("relay.tools_count")] or 0),
                                schema_chars=int(c[N("relay.tools_schema_chars")] or 0), status=200 if c["span.status"] in ("ok", "invalid_argument") else 500,
                                up=up, in_tok=int(c[N("gen_ai.usage.input_tokens")] or 0), out_tok=int(c[N("gen_ai.usage.output_tokens")] or 0),
                                cached=int(c[N("gen_ai.usage.input_tokens.cached")] or 0), reasoning=int(c[N("gen_ai.usage.output_tokens.reasoning")] or 0),
                                s=round(c["precise.finish_ts"] - c["precise.start_ts"], 2), n_tool_calls=len(names), tool_names=names,
                                bad=[bad] if bad else [], err=(c[S("relay.upstream_error")] or None),
                                **pasted_pages(c[S("gen_ai.input.messages")]))) + "\n")
    for x in tools:
        if x["trace"] not in by_trace: continue
        h, t = by_trace[x["trace"]]
        f.write(json.dumps(dict(h=h, t=t, tool=x[S("gen_ai.tool.name")], t0=x["precise.start_ts"], t1=x["precise.finish_ts"],
                                args=(x[S("gen_ai.tool.input")] or "")[:400], out_chars=int(x[N("relay.tool_output_chars")] or 0), out=(x[S("gen_ai.tool.output")] or "")[:1500],
                                error_kind=tool_error_kind(x[S("gen_ai.tool.output")] or ""),
                                error=bool(tool_error_kind(x[S("gen_ai.tool.output")] or "")))) + "\n")
print(f"{ENV}: {len(runs)} runs, {len(chats)} model calls, {len(tools)} tool calls -> {OUT}", file=sys.stderr)
