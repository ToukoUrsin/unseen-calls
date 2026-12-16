"""One-command check of every number in the post, read live from Sentry's API (and GitHub/PyPI) at request time.

    curl -s https://hk-sentry-2026-12-02.fly.dev/verify            # the 12 chats, the fix run, #3700, live runs, the Nemotron study, stars, downloads
    curl -s https://hk-sentry-2026-12-02.fly.dev/verify?format=json
    curl -sN https://hk-sentry-2026-12-02.fly.dev/verify/live      # start a fresh run now and print both token totals for it

aider's side is what aider printed in each chat's terminal (web/static/data/aider_printed.json, copied verbatim from the
bench logs in runs/). Sentry's side is summed from the gen_ai.chat spans Sentry stored, with Sentry's own cost fields next
to Anthropic's list price for Claude Haiku 4.5 ($1 per million input tokens, $5 per million output)."""
import asyncio, json, os, re, statistics, time
from pathlib import Path
import httpx

ORG = os.environ.get("SENTRY_ORG", "touko-ursin"); PROJ = os.environ.get("SENTRY_PROJECT_ID", "4512580045701120")
TOKEN = os.environ.get("SENTRY_READ_TOKEN")
DATA = Path(__file__).parent / "static" / "data"
RUNS = {"stock": ["sentry-aider-haiku", "sentry-aider-haiku-b"], "fix": ["sentry-aider-haiku-fix3"], "clear": ["sentry-aider-haiku-clear"], "stock2": ["sentry-aider-haiku-r2"], "clear2": ["sentry-aider-haiku-clear-r2"],
        "stock3": ["sentry-aider-haiku-r3"], "keep": ["sentry-aider-haiku-keep"],
        "stock4": ["sentry-aider-haiku-r4"], "keep2": ["sentry-aider-haiku-keep2"]}
LIST_IN, LIST_OUT = 1.0, 5.0
SITE = "https://hk-sentry-2026-12-02.fly.dev"
CACHE = {}
try:   # the twelve opencode chats of the study (the environment also holds a test chat and a run cut short by a dropped tunnel)
    OC_CONVS = [c["conversation"] for c in json.loads((DATA / "sessions_opencode.json").read_text())["chats"].values() if c.get("conversation")]
except Exception:
    OC_CONVS = []

SENTRY_SLOTS = asyncio.Semaphore(int(os.environ.get("SENTRY_CONCURRENCY", "4")))   # Sentry rate-limits bursts of parallel queries (429)

async def _get(c, p):
    r = None
    for i in range(6):
        try:
            async with SENTRY_SLOTS:
                r = await c.get(f"https://sentry.io/api/0/organizations/{ORG}/events/", params=p, headers={"Authorization": "Bearer " + TOKEN}, timeout=40)
            if r.status_code != 429: r.raise_for_status(); return r
            wait = float(r.headers.get("retry-after") or 0) or 1.5 * 2 ** i
        except httpx.TransportError:
            wait = 1.5 * 2 ** i
        await asyncio.sleep(min(wait, 20))
    if r is None: raise httpx.ConnectError("Sentry did not answer")
    r.raise_for_status(); return r

async def events(c, params, pages=10):
    rows, cursor = [], None
    for _ in range(pages):
        # Sentry samples large span queries unless asked for full accuracy
        p = list(params) + [("project", PROJ), ("per_page", "100"), ("sampling", "HIGHEST_ACCURACY")] + ([("cursor", cursor)] if cursor else [])
        r = await _get(c, p)
        rows += r.json().get("data", [])
        m = re.search(r'<[^>]*cursor=([^&>]+)[^>]*>; rel="next"; results="true"', r.headers.get("link", ""))
        if not m: break
        cursor = m.group(1)
    return rows

SO_NOTE = {"live-aider": " (one-task Run it live runs: the chat ends before most summaries come back, so few are decided)", "live-summaries": " (the live summary check, stock and fixed lanes together; /verify/summaries splits them)"}
SUMMARY_ENVS = ["sentry-aider-haiku-r3", "sentry-aider-haiku-keep", "sentry-aider-haiku-r4", "sentry-aider-haiku-keep2", "sentry-aider-nemo-stock", "sentry-aider-nemo-keep", "sentry-aider-real-stock", "sentry-aider-real-keep"]

F_SPAN = ["gen_ai.conversation.id", "aider.call_kind", "count()", "sum(gen_ai.usage.input_tokens)", "sum(gen_ai.usage.output_tokens)",
          "sum(gen_ai.cost.input_tokens)", "sum(gen_ai.cost.output_tokens)", "sum(gen_ai.cost.total_tokens)"]

async def study():
    printed = json.loads((DATA / "aider_printed.json").read_text())
    out = {"read_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "source": "Sentry API /organizations/%s/events/, dataset spans and errors; this read is cached for up to a minute and refreshed in the background" % ORG,
           "list_price_per_million": {"input": LIST_IN, "output": LIST_OUT, "model": "claude-haiku-4-5-20251001"}}
    async with httpx.AsyncClient() as c:
        # every independent Sentry read at once: a cold /verify used to take about a minute
        T_oc = asyncio.ensure_future(events(c, [("dataset", "spans"), ("statsPeriod", "30d"), ("query", "span.op:gen_ai.chat" + (" gen_ai.conversation.id:[" + ",".join(OC_CONVS) + "]" if OC_CONVS else "")), ("environment", "sentry-opencode-haiku"), ("field", "relay.call_kind"), ("field", "count()"),
                                               ("field", "sum(gen_ai.usage.input_tokens)"), ("field", "sum(gen_ai.usage.input_tokens.cached)"), ("field", "sum(gen_ai.usage.output_tokens)")]))
        T_lat = {g: asyncio.ensure_future(events(c, [("dataset", "spans"), ("statsPeriod", "30d"), ("query", "span.op:gen_ai.chat")] + [("environment", e) for e in envs] + [("field", "aider.call_kind"), ("field", "count()"), ("field", "p50(span.duration)"), ("field", "p95(span.duration)"), ("field", "sum(span.duration)")]))
                 for g, envs in (("stock runs 3-4", ["sentry-aider-haiku-r3", "sentry-aider-haiku-r4"]), ("summaries kept, 2 runs", ["sentry-aider-haiku-keep", "sentry-aider-haiku-keep2"]))}
        T_ss = asyncio.ensure_future(events(c, [("dataset", "spans"), ("statsPeriod", "30d"), ("query", 'span.op:gen_ai.invoke_agent span.description:"invoke_agent aider: chat summaries"'), ("field", "environment"), ("field", "count()")]))
        T_so = asyncio.ensure_future(events(c, [("dataset", "spans"), ("statsPeriod", "30d"), ("query", "span.op:aider.summary_result"), ("field", "environment"), ("field", "span.description"), ("field", "count()")]))
        T_in = asyncio.ensure_future(events(c, [("dataset", "spans"), ("statsPeriod", "30d"), ("query", "span.op:gen_ai.chat")] + [("environment", e) for e in SUMMARY_ENVS] + [("field", "environment"), ("field", "count()"), ("field", "sum(gen_ai.usage.input_tokens)")]))
        T_er = asyncio.ensure_future(events(c, [("dataset", "errors"), ("statsPeriod", "30d"), ("query", 'message:"cannot schedule new futures after shutdown"'), ("field", "environment"), ("field", "count()"), ("field", "count_unique(trace)")]))
        T_lv = asyncio.ensure_future(events(c, [("dataset", "spans"), ("statsPeriod", "30d"), ("query", "span.op:gen_ai.chat"), ("environment", "live-aider"), ("field", "gen_ai.conversation.id"), ("field", "aider.call_kind"), ("field", "count()"), ("sort", "gen_ai.conversation.id")], pages=30))
        T_oa = asyncio.ensure_future(events(c, [("dataset", "spans"), ("statsPeriod", "30d"), ("query", "span.op:gen_ai.chat"), ("environment", "sessions-openai"), ("field", "relay.call_kind"), ("field", "count()"),
                              ("field", "sum(gen_ai.usage.input_tokens)"), ("field", "sum(gen_ai.usage.input_tokens.cached)"), ("field", "sum(gen_ai.usage.output_tokens)")]))
        T_pr = asyncio.ensure_future(events(c, [("dataset", "spans"), ("statsPeriod", "30d"), ("query", "span.op:gen_ai.chat gen_ai.request.model:claude-haiku-4-5-20251001"), ("field", "environment"),
                              ("field", "sum(gen_ai.usage.input_tokens)"), ("field", "sum(gen_ai.usage.output_tokens)"), ("field", "sum(gen_ai.cost.input_tokens)"), ("field", "sum(gen_ai.cost.output_tokens)"), ("field", "min(timestamp)"), ("field", "max(timestamp)")]))
        pre = await asyncio.gather(*(events(c, [("dataset", "spans"), ("statsPeriod", "30d"), ("query", "span.op:gen_ai.chat")] + [("environment", e) for e in envs] + [("field", f) for f in F_SPAN]) for envs in RUNS.values()),
                                   sweep(c), aider_source(c))
        RUN_ROWS = dict(zip(RUNS, pre[:len(RUNS)])); SWEEP, SRC = pre[len(RUNS)], pre[len(RUNS) + 1]
        for run, envs in RUNS.items():
            rows = RUN_ROWS[run]
            chats, kinds = {}, {}
            for r in rows:
                cid = r.get("gen_ai.conversation.id"); k = r.get("aider.call_kind") or "unlabelled"
                v = [float(r.get(f) or 0) for f in F_SPAN[2:]]
                for d, key in ((chats, cid), (kinds, k)):
                    a = d.setdefault(key, [0.0] * 6)
                    for i in range(6): a[i] += v[i]
            cl = {}
            for cid, a in sorted(chats.items(), key=lambda x: int(x[0].split("s")[-1])):
                p = printed[run].get(cid, {})
                aider = p.get("wrapper_total") if run == "fix" else p.get("session_cost")
                lst = a[1] / 1e6 * LIST_IN + a[2] / 1e6 * LIST_OUT
                cl[cid] = {"calls": int(a[0]), "input_tokens": int(a[1]), "output_tokens": int(a[2]), "at_list_price": round(lst, 4), "sentry_cost_field": round(a[5], 4),
                           "aider_printed": aider, "tasks_passed": p.get("tasks_passed"), "aider_line": p.get("wrapper_line") if run == "fix" else p.get("last_cost_line"), "aider_tokens_sent_printed": p.get("tokens_sent_printed"), "log": p.get("log")}
            tot = [sum(x[i] for x in chats.values()) for i in range(6)]
            out[run] = {"environments": envs, "chats": cl,
                        "total": {"calls": int(tot[0]), "input_tokens": int(tot[1]), "output_tokens": int(tot[2]), "at_list_price": round(tot[1] / 1e6 * LIST_IN + tot[2] / 1e6 * LIST_OUT, 2),
                                  "sentry_cost_field": round(tot[5], 2), "aider_printed": round(sum((c["aider_printed"] or 0) for c in cl.values()), 4),
                                  "aider_tokens_sent_printed": sum((c["aider_tokens_sent_printed"] or 0) for c in cl.values()),
                                  "tasks_passed": sum((c["tasks_passed"] or 0) for c in cl.values()) if any(c["tasks_passed"] is not None for c in cl.values()) else None,
                                  "sentry_price_per_million_in": round(tot[3] / tot[1] * 1e6, 4) if tot[1] else None, "sentry_price_per_million_out": round(tot[4] / tot[2] * 1e6, 4) if tot[2] else None,
                                  "largest_chat_difference": round(max(abs((c["aider_printed"] or 0) - c["at_list_price"]) for c in cl.values()), 4) if cl else None},
                        "by_kind": {k: {"calls": int(a[0]), "input_tokens": int(a[1]), "output_tokens": int(a[2]), "at_list_price": round(a[1] / 1e6 * LIST_IN + a[2] / 1e6 * LIST_OUT, 2)} for k, a in kinds.items()}}
        er = await T_er
        out["issue_3700_runtime_error"] = {r["environment"]: {"events": int(r["count()"]), "traces": int(r["count_unique(trace)"])} for r in er}
        lv = await T_lv
        conv = {}
        for r in lv:
            if r.get("gen_ai.conversation.id") and r.get("aider.call_kind"): conv.setdefault(r["gen_ai.conversation.id"], set()).add(r["aider.call_kind"])
        out["live_runs"] = {"runs": len(conv), "with_a_hidden_call": sum(1 for k in conv.values() if k & {"summary", "commit message"}),
                            "with_a_summary": sum(1 for k in conv.values() if "summary" in k), "with_a_commit_message": sum(1 for k in conv.values() if "commit message" in k)}
        ext = {}
        try: ext["github_stars"] = (await c.get("https://api.github.com/repos/Aider-AI/aider", timeout=20)).json()["stargazers_count"]; ext["github_source"] = "https://api.github.com/repos/Aider-AI/aider"
        except Exception as e: ext["github_stars"] = None
        try: ext["pypi_downloads_last_month"] = (await c.get("https://pypistats.org/api/packages/aider-chat/recent", timeout=20)).json()["data"]["last_month"]; ext["pypi_source"] = "https://pypistats.org/api/packages/aider-chat/recent"
        except Exception: ext["pypi_downloads_last_month"] = None
        out["aider_popularity_now"] = ext
        out["nemotron_sweep"] = SWEEP
        out["aider_source"] = SRC
        oa = await T_oa
        P_IN, P_CACHED, P_OUT = 0.40, 0.10, 1.60   # gpt-4.1-mini, OpenAI's price per million tokens
        kinds = {r.get("relay.call_kind") or "agent_step": {"calls": int(r["count()"]), "input_tokens": int(r["sum(gen_ai.usage.input_tokens)"] or 0), "cached_input_tokens": int(r["sum(gen_ai.usage.input_tokens.cached)"] or 0), "output_tokens": int(r["sum(gen_ai.usage.output_tokens)"] or 0)} for r in oa}
        for k in kinds.values():
            k["at_list_price"] = round((k["input_tokens"] * P_IN + k["output_tokens"] * P_OUT) / 1e6, 4)
            k["at_openai_prices_with_cache"] = round(((k["input_tokens"] - k["cached_input_tokens"]) * P_IN + k["cached_input_tokens"] * P_CACHED + k["output_tokens"] * P_OUT) / 1e6, 4)
        so = json.loads((DATA / "sessions_openai.json").read_text())["all"]
        out["openai_no_gateway"] = {"environment": "sessions-openai", "model": "gpt-4.1-mini", "price_per_million": {"input": P_IN, "cached_input": P_CACHED, "output": P_OUT}, "by_kind": kinds,
                                    "calls": sum(k["calls"] for k in kinds.values()), "hidden_calls": sum(k["calls"] for n, k in kinds.items() if n != "agent_step"),
                                    "at_list_price": round(sum(k["at_list_price"] for k in kinds.values()), 2), "at_openai_prices_with_cache": round(sum(k["at_openai_prices_with_cache"] for k in kinds.values()), 2),
                                    "aider_printed": so.get("aider_said_session_cost")}
        pr = await T_pr
        so = {}
        for x in await T_so:
            if re.search(r"-test|smoke", x["environment"]): continue   # setup checks of the live summary run and the sqlparse study, not results
            so.setdefault(x["environment"], {})[x["span.description"]] = int(x["count()"])
        for x in await T_ss:
            if x["environment"] in so: so[x["environment"]]["summaries started"] = int(x["count()"])
        out["summary_outcomes"] = so
        out["input_tokens_by_environment"] = {x["environment"]: {"calls": int(x["count()"]), "input_tokens": int(x["sum(gen_ai.usage.input_tokens)"] or 0)} for x in await T_in}
        out["model_time"] = {g: {x["aider.call_kind"]: {"calls": int(x["count()"]), "p50_s": round(x["p50(span.duration)"] / 1000, 1), "p95_s": round(x["p95(span.duration)"] / 1000, 1), "total_s": round(x["sum(span.duration)"] / 1000)} for x in await t if x.get("aider.call_kind")} for g, t in T_lat.items()}
        try:
            ocs = json.loads((DATA / "sessions_opencode.json").read_text())["all"]
            out["opencode"] = {"environment": "sentry-opencode-haiku", "by_kind": {r.get("relay.call_kind") or "agent_step": {"calls": int(r["count()"]), "input_tokens": int(r["sum(gen_ai.usage.input_tokens)"] or 0),
                               "cache_read_tokens": int(r["sum(gen_ai.usage.input_tokens.cached)"] or 0), "output_tokens": int(r["sum(gen_ai.usage.output_tokens)"] or 0)} for r in await T_oc},
                               "opencode_printed_usd": ocs["opencode_printed_usd"], "relay_usd": ocs["relay_usd"], "title_usd": ocs["hidden_usd"], "tasks_passed": ocs["tasks_passed"]}
        except Exception as e:
            out["opencode"] = {"error": str(e)[:200]}
        out["sentry_price_history"] = sorted([{"environment": r["environment"], "first_span": time.strftime("%Y-%m-%d %H:%M", time.gmtime(r["min(timestamp)"])), "last_span": time.strftime("%Y-%m-%d %H:%M", time.gmtime(r["max(timestamp)"])),
                                                "usd_per_million_in": round(r["sum(gen_ai.cost.input_tokens)"] / r["sum(gen_ai.usage.input_tokens)"] * 1e6, 4), "usd_per_million_out": round(r["sum(gen_ai.cost.output_tokens)"] / r["sum(gen_ai.usage.output_tokens)"] * 1e6, 4)}
                                               for r in pr if str(r.get("environment", "")).startswith("sentry-aider") and r.get("sum(gen_ai.usage.input_tokens)") and r.get("sum(gen_ai.usage.output_tokens)")], key=lambda x: x["first_span"])
    return out

AIDER_RAW = "https://raw.githubusercontent.com/Aider-AI/aider/v0.86.2/aider/"
SOURCE_CHECKS = [("models.py", 327, 327, "every model starts with a 1,024-token chat history budget"),
                 ("models.py", 344, 347, "a model aider knows (Claude Haiku 4.5: 200k input) gets 1/16 of its input window, capped at 8,192 tokens; one it doesn't know keeps 1,024"),
                 ("repo.py", 361, 361, "the commit message writer calls simple_send_with_retries"),
                 ("history.py", 116, 116, "the chat summarizer calls simple_send_with_retries"),
                 ("models.py", 1044, 1049, "simple_send_with_retries returns the reply's text and drops its usage"),
                 ("coders/base_coder.py", 2016, 2019, "without usage on a streamed reply, aider estimates the tokens itself"),
                 ("coders/base_coder.py", 1031, 1032, "a finished chat summary replaces the history only if the history has not changed since"),
                 ("coders/base_coder.py", 1036, 1045, "after starting a summary, aider adds the edit notice to the history it is comparing against"),
                 ("args.py", 185, 191, "the weak model is documented as the one for commit messages and chat history summarization"),
                 ("args.py", 233, 237, "prompt caching is off unless you ask for it")]

async def aider_source(c):
    """The aider lines the post cites, fetched from GitHub at v0.86.2, and the maintainer's comment on #2468."""
    out = {"checks": []}
    files = {}
    for path, a, b, claim in SOURCE_CHECKS:
        try:
            if path not in files: files[path] = (await c.get(AIDER_RAW + path, timeout=20)).text.split("\n")
            out["checks"].append({"url": f"https://github.com/Aider-AI/aider/blob/v0.86.2/aider/{path}#L{a}-L{b}", "claim": claim, "lines": files[path][a - 1:b]})
        except Exception as e:
            out["checks"].append({"url": path, "claim": claim, "error": str(e)[:100]})
    try:
        cs = (await c.get("https://api.github.com/repos/Aider-AI/aider/issues/2468/comments", timeout=20)).json()
        q = next((x for x in cs if "only ever be an estimate" in (x.get("body") or "")), None)
        if q: out["quote_2468"] = {"author": q["user"]["login"], "date": q["created_at"][:10], "url": q["html_url"], "text": " ".join(q["body"].split())[:200]}
    except Exception:
        pass
    return out

async def sweep(c):
    """The film's five-printer comparison: every run on the live page's recorded timetable (runs.json names its Sentry trace), read back from Sentry environment sweep-2."""
    runs = json.loads((DATA / "runs.json").read_text())["runs"]
    want = {x["result"]["trace_id"]: (lane, task, x["result"]) for task, v in runs.items() for lane, x in v.items() if (x.get("result") or {}).get("trace_id")}
    rows = await events(c, [("dataset", "spans"), ("statsPeriod", "30d"), ("query", "span.op:gen_ai.chat"), ("environment", "sweep-2"), ("field", "trace"), ("field", "relay.call_kind"), ("field", "count()"), ("field", "sum(gen_ai.usage.input_tokens)"), ("sort", "trace")], pages=20)
    per = {}
    for r in rows:
        if r.get("trace") not in want: continue
        n = int(r.get("sum(gen_ai.usage.input_tokens)") or 0); kind = r.get("relay.call_kind") or "agent_step"; hid = kind != "agent_step"
        a = per.setdefault(r["trace"], [0, 0, 0, {}]); a[0] += n; a[1] += n if hid else 0; a[2] += int(r.get("count()") or 0)
        if hid: a[3][kind] = a[3].get(kind, 0) + n
    lanes = {}
    for t, (lane, task, res) in want.items():
        if t not in per: continue
        L = lanes.setdefault(lane, {"runs": 0, "calls": 0, "input_tokens": 0, "hidden_input_tokens": 0, "hidden_by_kind": {}, "per_run": [], "same_as_page": 0})
        a = per[t]
        for k, n in a[3].items(): L["hidden_by_kind"][k] = L["hidden_by_kind"].get(k, 0) + n
        L["runs"] += 1; L["solved"] = L.get("solved", 0) + (1 if res.get("passed") else 0); L["calls"] += a[2]; L["input_tokens"] += a[0]; L["hidden_input_tokens"] += a[1]; L["per_run"].append(a[0]); L["same_as_page"] += a[0] == res.get("in_tok")
    for L in lanes.values():
        L["hidden_share"] = round(L["hidden_input_tokens"] / L["input_tokens"], 3) if L["input_tokens"] else 0.0
        L["median_input_tokens_per_run"] = int(statistics.median(L.pop("per_run")))
    gc = {lane: {"trace": t, "input_tokens": per[t][0], "hidden_input_tokens": per[t][1], "calls": per[t][2]} for t, (lane, task, res) in want.items() if task == "go-counting" and t in per}
    return {"environment": "sweep-2", "runs_on_page": len(want), "found_in_sentry": len(per), "lanes": lanes, "go_counting": gc}

_RUNNING = {}
async def cached():
    """One read at a time: concurrent requests (and the warm-up at start) share it."""
    if TOKEN and (not CACHE.get("v") or time.time() - CACHE["t"] > 60):
        if "task" not in _RUNNING or _RUNNING["task"].done(): _RUNNING["task"] = asyncio.ensure_future(_refresh())
        if not CACHE.get("v"): await asyncio.shield(_RUNNING["task"])   # nothing read yet: wait
        elif time.time() - CACHE["t"] > 120:   # older than two minutes: wait up to 25 s for the fresh read
            try: await asyncio.wait_for(asyncio.shield(_RUNNING["task"]), 25)
            except asyncio.TimeoutError: pass
    if CACHE.get("v"): return CACHE["v"]
    snap = json.loads((DATA / "verify_snapshot.json").read_text())
    snap["note"] = "Sentry's API did not answer just now (or no read token); this is the last saved answer, read at the time shown."
    return snap

async def _refresh():
    if True:
        try:
            v = await study()
            if v["stock"]["total"]["calls"]:
                CACHE.update(t=time.time(), v=v); (Path("/tmp") / "verify_last.json").write_text(json.dumps(v))
        except Exception as e:
            CACHE.setdefault("err", str(e)[:200])
    if CACHE.get("v"): return CACHE["v"]
    snap = json.loads((DATA / "verify_snapshot.json").read_text())
    snap["note"] = "Sentry's API did not answer just now (or no read token); this is the last saved answer, read at the time shown."
    return snap

def text(v):
    L = [f"Unseen calls: every number in the post, read from Sentry's API at {v['read_at']}", f"  ({v['source']})", ""]
    if v.get("note"): L += ["  NOTE: " + v["note"], ""]
    for run, title in (("stock", "Stock aider 0.86.2, 12 chats on Claude Haiku 4.5"), ("fix", "Same task lists through fix/aider_counted.py"), ("clear", "Same task lists, stock aider, typing /clear after each task"), ("stock2", "Stock aider again: a second run of the same 12 task lists"), ("clear2", "/clear after each task again: a second run"), ("stock3", "Stock aider, a third run, with each summary's fate recorded"), ("keep", "aider with fix/aider_summaries.py (--keep-summaries)"), ("stock4", "Stock aider, a fourth run, beside the second summary-fix run"), ("keep2", "fix/aider_summaries.py again: a second run")):
        if run not in v: continue
        R = v[run]; T = R["total"]
        L += [f"{title}  (Sentry environments: {', '.join(R['environments'])})",
              f"  {'chat':<17}{'aider printed':>14}{'Sentry calls':>13}{'tokens in':>11}{'tokens out':>11}{'at list price':>14}{'Sentry cost field':>18}"]
        for cid, c in R["chats"].items():
            L.append(f"  {cid:<17}{('$%.4f' % c['aider_printed']) if c['aider_printed'] is not None else '-':>14}{c['calls']:>13}{c['input_tokens']:>11,}{c['output_tokens']:>11,}{'$%.4f' % c['at_list_price']:>14}{'$%.4f' % c['sentry_cost_field']:>18}")
        L += [f"  {'TOTAL':<17}{'$%.2f' % T['aider_printed']:>14}{T['calls']:>13}{T['input_tokens']:>11,}{T['output_tokens']:>11,}{'$%.2f' % T['at_list_price']:>14}{'$%.2f' % T['sentry_cost_field']:>18}",
              f"  aider's own 'Tokens: N sent' lines add up to {T['aider_tokens_sent_printed']:,}; Sentry recorded {T['input_tokens']:,} input tokens.",
              f"  Sentry's own price on these spans: ${T['sentry_price_per_million_in']}/M in, ${T['sentry_price_per_million_out']}/M out (Anthropic list: $1/M in, $5/M out)." + ("" if abs(T['sentry_cost_field'] - T['at_list_price']) < 0.01 else f" So Sentry's cost field reads ${T['sentry_cost_field']:.2f} where the same tokens at list price are ${T['at_list_price']:.2f}: the price differs, not the tokens (price history below)."),
              f"  Largest difference in one chat, aider printed vs list price: ${T['largest_chat_difference']}" + (f"; tasks whose tests pass after the chat: {T['tasks_passed']} of 96" if T.get('tasks_passed') is not None else ""),
              "  By part of aider: " + ", ".join(f"{k} {b['calls']} calls ${b['at_list_price']:.2f}" for k, b in sorted(R["by_kind"].items())), ""]
    L += ["#3700 RuntimeError ('cannot schedule new futures after shutdown') in Sentry, by environment: " + ", ".join(f"{e} {x['events']} events on {x['traces']} traces" for e, x in sorted(v["issue_3700_runtime_error"].items())), ""]
    so = v.get("summary_outcomes") or {}
    if so:
        L += ["What aider did with each chat summary it paid for (span op aider.summary_result, written by sentry_aider.py when aider decides): " + "; ".join(f"{e}{SO_NOTE.get(e, '')}: " + ", ".join(f"{k} {n}" for k, n in sorted(d.items())) for e, d in sorted(so.items())), ""]
    ti = v.get("input_tokens_by_environment") or {}
    if ti:
        L += ["Input tokens sent to the model per environment (sum of gen_ai.usage.input_tokens on the gen_ai.chat spans, all calls): " + "; ".join(f"{e} {d['input_tokens']:,} in {d['calls']} calls" for e, d in sorted(ti.items())), ""]
    mt = v.get("model_time") or {}
    if mt:
        L += ["Model time per part of aider (span.duration of the gen_ai.chat spans; summaries run in a background thread):"] + [f"  {g}: " + "; ".join(f"{k} {d['calls']} calls, median {d['p50_s']} s, p95 {d['p95_s']} s, total {d['total_s']:,} s" for k, d in sorted(m.items())) for g, m in mt.items()] + [""]
    oc = v.get("opencode") or {}
    if oc.get("by_kind"):
        L += [f"opencode on the same 12 task lists (Sentry environment {oc['environment']}, every call through the relay): calls by kind from Sentry: " + ", ".join(f"{k} {b['calls']} calls, {b['input_tokens']:,} in ({b['cache_read_tokens']:,} cache reads), {b['output_tokens']:,} out" for k, b in sorted(oc['by_kind'].items())),
              f"  opencode's own session costs add up to ${oc['opencode_printed_usd']:.2f}; the relay's usage at Anthropic's prices (cache included) ${oc['relay_usd']:.2f}; title calls ${oc['title_usd']:.2f}; tasks passing {oc['tasks_passed']} of 96 (saved from the run).", ""]
    lr = v["live_runs"]
    L += [f"Live runs on the demo page so far (environment live-aider): {lr['runs']}, {lr['with_a_hidden_call']} with a call aider never shows ({lr['with_a_commit_message']} with a commit message, {lr['with_a_summary']} with a summary).", ""]
    ph = v.get("sentry_price_history")
    if ph:
        L += ["Sentry's own price for claude-haiku-4-5-20251001, per environment, in time order (UTC; cost fields divided by token counts):"] + [f"  {x['first_span']} to {x['last_span']}  {x['environment']:<26} ${x['usd_per_million_in']}/M in, ${x['usd_per_million_out']}/M out" for x in ph] + [""]
    s = v.get("nemotron_sweep")
    if s:
        L += [f"Nemotron study, read back from Sentry environment {s['environment']} ({s['found_in_sentry']} of the {s['runs_on_page']} recorded runs on the live page; the film's five printers; 'solved' is each run's test result as recorded on the page)",
              f"  {'lane':<11}{'runs':>6}{'solved':>8}{'calls':>7}{'input tokens':>14}{'hidden':>9}{'median per run':>16}{'same as page':>14}"]
        for k in ("bare", "aider", "aider-fix", "opencode", "goose"):
            if k in s["lanes"]:
                x = s["lanes"][k]; L.append(f"  {k:<11}{x['runs']:>6}{x.get('solved', 0):>8}{x['calls']:>7}{x['input_tokens']:>14,}{x['hidden_share']:>9.1%}{x['median_input_tokens_per_run']:>16,}{x['same_as_page']:>14}")
        L += ["  Hidden tokens by kind of call: " + "; ".join(f"{k}: " + ", ".join(f"{kk} {vv:,}" for kk, vv in sorted(x.get('hidden_by_kind', {}).items())) for k, x in s["lanes"].items() if x.get("hidden_by_kind"))]
        g = s["go_counting"]
        if "bare" in g and "aider" in g:
            L += [f"  Heaviest exercise, go-counting: bare model {g['bare']['input_tokens']:,} input tokens, aider {g['aider']['input_tokens']:,} ({g['aider']['hidden_input_tokens']:,} in summaries). Traces: {SITE}/trace/{g['bare']['trace']}  {SITE}/trace/{g['aider']['trace']}"]
        L.append("")
    o = v.get("openai_no_gateway")
    if o:
        L += [f"No gateway: the same task lists on {o['model']}, straight to OpenAI's API through the tracing relay (Sentry environment {o['environment']}):",
              f"  {o['calls']} model calls, {o['hidden_calls']} of them commit messages and summaries; aider printed ${o['aider_printed']:.2f}; the calls come to ${o['at_list_price']:.2f} at OpenAI's list price and ${o['at_openai_prices_with_cache']:.2f} with OpenAI's automatic prompt caching priced in.",
              "  " + "; ".join(f"{n}: {k['calls']} calls, {k['input_tokens']:,} in ({k['cached_input_tokens']:,} cached), {k['output_tokens']:,} out" for n, k in sorted(o["by_kind"].items())), ""]
    for fn, title in (("tokenizer_check.json", "Why aider counts its answers low (saved run of analysis/tokenizer_check.py; rerun it with your own Anthropic key, count_tokens is free)"),
                      ("gateway_check.json", "My gateway against Anthropic's own count (saved run of analysis/gateway_check.py)")):
        try: t = json.loads((DATA / fn).read_text())
        except Exception: continue
        L.append(title + ":")
        if "total" in t:
            L += [f"  aider's estimate {t['total']['aider_estimate']:,} tokens, Anthropic count_tokens {t['total']['anthropic_count']:,} ({t['total']['anthropic_per_aider']}x) on aider's prompts and {len(t['rows']) - 4} exercises' files"]
        else:
            L += [f"  {r['copies']}x text: Anthropic count_tokens {r['anthropic_count_tokens']:,}, gateway reported {r['gateway_reported_input']:,} (+{r['difference']}, the preamble)" for r in t["rows"]]
        L.append("")
    src = v.get("aider_source")
    if src:
        L += ["aider's own source at v0.86.2, fetched from GitHub now (the lines the post cites):"]
        for ch in src["checks"]:
            L += [f"  {ch['claim']}: {ch['url']}"] + ["      " + ln for ln in ch.get("lines", [])]
        q = src.get("quote_2468")
        if q: L += [f"  aider's author on #2468 ({q['date']}, {q['url']}): \"{q['text']}\""]
        L.append("")
    a = v["aider_popularity_now"]
    L += [f"aider on GitHub: {a.get('github_stars')} stars ({a.get('github_source')})" + (f"; PyPI downloads last month: {a['pypi_downloads_last_month']:,} ({a.get('pypi_source')})" if a.get('pypi_downloads_last_month') else "") + ".", "",
          f"Run one yourself now and get both token totals for it (what aider printed, what was sent; tokens, as the live model is free):  curl -sN {SITE}/verify/live",
          f"Run the summary check yourself (stock aider and aider + fix side by side on one two-task chat, then what each did with its summaries, read back from Sentry; three to eight minutes, depending on NVIDIA's free endpoint, plus Sentry's delay):  curl -sN {SITE}/verify/summaries", ""]
    return "\n".join(L) + "\n"

KIND = {"agent_step": "answer", "summary": "chat summary (not shown to you)", "commit_message": "commit message (not shown to you)"}

async def live(begin, LIVE, inside, task):
    """Streams a fresh live run as plain text, then what aider printed, what the tracing relay counted, and what Sentry recorded inside aider."""
    st, r = begin(task)
    if st == 409 and r.get("task") == "summaries":
        yield f"The live summary check is going (one live run at a time). Follow it with: curl -sN {SITE}/verify/summaries , or ask again in a few minutes.\n"; return
    if st != 200 and not (st == 409 and r.get("run")):   # busy with another exercise: watch that run instead
        yield f"Could not start a run: {r.get('error')}\n"; return
    rid = r["run"]
    yield (f"Another visitor's live run on {r.get('task')} is going (one runs at a time), so this follows that run.\n" if r.get("joined") else f"Started live run {rid} on {task}: the bare model and aider, on a free Nemotron model.\n")
    yield "Each model call as it lands (from the tracing relay):\n"
    i, ends, t0 = 0, {}, time.time()
    while time.time() - t0 < 600:
        s = LIVE.get(rid)
        if not s: break
        while i < len(s["events"]):
            ev = s["events"][i]; i += 1
            if ev.get("type") == "chat":
                yield f"  {ev.get('harness'):<6} {KIND.get(ev.get('kind'), ev.get('kind')):<36} {int(ev.get('in_tok') or 0):>8,} tokens in\n"
            elif ev.get("type") == "end": ends[ev.get("harness")] = ev
            elif ev.get("type") == "unavailable": yield "\n" + ev["message"] + "\n"; return
            elif ev.get("type") == "done": t0 = 0
        if t0 == 0: break
        await asyncio.sleep(1)
    a = ends.get("aider", {}); b = ends.get("bare", {})
    yield "\nResult:\n"
    yield f"  bare model: {int(b.get('in_tok') or 0):,} tokens in, tests {b.get('tests_passed')} passed, {b.get('tests_failed')} failed\n"
    yield f"  aider printed to its user: {int(a.get('said_sent') or 0):,} tokens sent ({a.get('self_report') or 'no Tokens line'})\n"
    yield f"  the tracing relay counted: {int(a.get('in_tok') or 0):,} tokens in over {a.get('calls')} calls, {a.get('hidden_calls', 0)} of them hidden ({int(a.get('hidden_in_tok') or 0):,} tokens)\n"
    yield f"  tests: {a.get('tests_passed')} passed, {a.get('tests_failed')} failed\n"
    yield "\nWaiting for Sentry's record from inside aider (Sentry can take up to about five minutes to make spans searchable)...\n"
    for _ in range(26):
        await asyncio.sleep(15)
        j = await inside(rid)
        if j.get("calls_by_kind"):
            yield f"  Sentry (env live-aider, conversation live:{rid}): calls by part of aider {json.dumps(j['calls_by_kind'])}, {j.get('input_tokens'):,} input tokens with a count\n"
            for e in j.get("errors") or []: yield f"  Sentry error on this run's trace: {e.get('title')} x{e.get('count')}\n"
            if j.get("trace_id"): yield f"  spans: {SITE}/trace/{j['trace_id']}\n"
            yield ("  (Calls aider made at quit while hitting #3700 reach Sentry without token counts, so Sentry's token sum can be lower than the relay's.)\n" if j.get("errors") else "")
            return
        yield "  ...\n"
    yield "  Sentry had no spans for this run yet; try curl -s " + SITE + "/api/inside/" + rid + " in a few minutes.\n"
