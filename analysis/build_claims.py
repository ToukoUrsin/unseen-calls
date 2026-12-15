"""Builds web/static/claims.html: every number in the DEV post, how it is computed, and a link to the spans it comes from.
Reads only the data files the live page serves. python3 analysis/build_claims.py"""
import json, statistics, html
from pathlib import Path
D = Path(__file__).resolve().parent.parent / "web" / "static" / "data"
N = json.loads((D / "numbers.json").read_text()); RJ = json.loads((D / "runs.json").read_text())
SH = json.loads((D / "sessions_haiku.json").read_text()); SF = json.loads((D / "sessions_haiku_fixed.json").read_text())
SO = json.loads((D / "sessions_openai.json").read_text()); SDH = json.loads((D / "sessions_haiku_direct.json").read_text())
SSN = json.loads((D / "sessions_sentry.json").read_text()); SSF = json.loads((D / "sessions_sentry_fix.json").read_text()) if (D / "sessions_sentry_fix.json").exists() else None
L, P, runs = N["lanes"], N["paired"], N["runs"]
LS = json.loads((D / "live_stats.json").read_text()) if (D / "live_stats.json").exists() else None
SR = json.loads((D / "sentry_rates.json").read_text()) if (D / "sentry_rates.json").exists() else None
f = lambda x: f"{x:,.0f}"
d2 = lambda x: "$" + f"{x:.2f}"
d4 = lambda x: "$" + f"{x:.4f}"
h = lambda s: html.escape(str(s), quote=False)   # apostrophes stay plain, so the page also reads cleanly as raw HTML
T = lambda tid, label=None: f"<a href='trace/{tid}'>{h(label or 'spans')}</a>" if tid else ""
out = []
def sec(title, body): out.append(f"<section><h2>{h(title)}</h2>{body}</section>")
def table(head, rows):
    return ("<div class=tbl-wrap><table><thead><tr>" + "".join(f"<th>{h(x)}</th>" for x in head) + "</tr></thead><tbody>" +
            "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</tbody></table></div>")
yn = lambda r: "yes" if r["passed"] else "no"
# 1. the headline run
gc = {(r["harness"], r.get("rep") or 1): r for r in runs if r["task"] == "go-counting"}
b, a1, a2, fx = gc[("bare", 1)], gc[("aider", 1)], gc.get(("aider", 2)), gc[("aider-fix", 1)]
rows = [["bare model", f(b["in_tok"]), f(b["hidden_in_tok"]), b["calls"], yn(b), T(b["trace_id"])],
        ["aider as installed", f(a1["in_tok"]), f(a1["hidden_in_tok"]), a1["calls"], yn(a1), T(a1["trace_id"])]]
if a2: rows.append(["aider as installed, second run", f(a2["in_tok"]), f(a2["hidden_in_tok"]), a2["calls"], yn(a2), T(a2["trace_id"])])
rows.append(["aider, two settings changed", f(fx["in_tok"]), f(fx["hidden_in_tok"]), fx["calls"], yn(fx), T(fx["trace_id"])])
def sentry_sec(title, S, fix=False):
    A = S["all"]
    head = ["Chat", "Model calls", "Commit message calls", "Summary calls", "aider printed" if not fix else "wrapper printed", "Sentry's tokens at list price" if not fix else "Sentry's tokens at list price", "#3700 lines at quit", "Sentry spans"]
    rows = [[k[1:], int(c["calls"]), int((c["by_kind"].get("commit message") or {}).get("calls", 0)), int((c["by_kind"].get("summary") or {}).get("calls", 0)),
             d2(c["wrapper_said"] if fix else c["aider_said_session_cost"]), d2(c["list_usd"] if fix else c["sentry_cost_usd"]), "yes" if c["issue_3700_lines"] else "no", T(c.get("trace_id"))] for k, c in S["chats"].items()]
    cu = (lambda v: v["in_tok"] / 1e6 + 5 * v["out_tok"] / 1e6) if fix else (lambda v: v["cost_usd"])   # the rerun at list price, as the table
    kinds = "; ".join(f"{h(k)}: {v['calls']:.0f} calls, {d2(cu(v))}" for k, v in sorted(A["by_kind"].items(), key=lambda x: -cu(x[1])))
    hid = sum(cu(v) for k, v in A["by_kind"].items() if k != "answer") if fix else A["hidden_cost_usd"]
    sec(title, f"<p>Read back from Sentry's API by analysis/sessions_sentry.py: the <code>gen_ai.chat</code> spans Sentry's LiteLLM integration recorded, grouped by <code>aider.call_kind</code>, with Sentry's own cost (<code>gen_ai.cost.total_tokens</code>; at Haiku's list price on the first run, at Sentry's lower price on the rerun, see the price section). <b>{'wrapper' if fix else 'aider'} printed</b> is the last session cost line in that chat's terminal output (bench logs). Totals: printed <b>{d2(A['wrapper_said'] if fix else A['aider_said_session_cost'])}</b>, Sentry " + (f"<b>{d2(A['list_usd'])}</b> (Sentry's token counts at Haiku's list price, $1/M in and $5/M out, as in the first run; biggest difference in one chat {d2(A['max_chat_diff'])}). Sentry's own cost field on this rerun reads {d2(A['sentry_cost_usd'])} because Sentry's price for claude-haiku-4-5-20251001 dropped between the two runs (price section below), not because the tokens differ" if fix else f"<b>{d2(A['sentry_cost_usd'])}</b>") + f"; hidden calls {A['hidden_calls']:.0f} of {A['calls']:.0f}, {d2(hid)}. By part of aider: {kinds}. Gateway preamble, 91 tokens per call: {d2(A['preamble_usd'])}." + (f" In tokens: aider's own per-message <code>Tokens: N sent</code> lines add up to <b>{f(A['aider_said_tokens_sent'])}</b> sent and {f(A['aider_said_tokens_received'])} received (analysis/said_tokens.py); Sentry recorded <b>{f(sum(v['in_tok'] for v in A['by_kind'].values()))}</b> input and {f(sum(v['out_tok'] for v in A['by_kind'].values()))} output tokens." if A.get('aider_said_tokens_sent') else "") + ("" if fix else " Agent runs on Sentry's Agents page count every aider step, not only model calls: the 480 <code>aider</code> runs are the five lines typed per task (/add, /read-only, the request, /test, /drop) over 96 tasks; 166 of them called the model; the 121 summary runs made 145 model calls, as one summary run can call the model more than once.") + " Model time by part of aider (sum of span durations): " + ", ".join(f"{h(k)} {v.get('model_s', 0):,.0f} s" for k, v in A['by_kind'].items()) + f". Sentry errors on these traces: {len(A['sentry_errors'])} traces with <code>RuntimeError: cannot schedule new futures after shutdown</code>.</p>" + table(head, rows))
sentry_sec(f"{SSN['all']['chats']} aider chats traced in process by sentry_aider.py", SSN)
if SR: sec("Sentry's own price per token, each run", "<p>analysis/sentry_rates.py sums Sentry's cost fields over the <code>gen_ai.chat</code> spans and divides by the token fields. " + " ".join(f"{h(k)} run ({', '.join(v['environments'])}): {v['calls']} calls, {f(v['input_tokens'])} input and {f(v['output_tokens'])} output tokens, Sentry's cost ${v['usd_per_million_in']:.4f} per million in and ${v['usd_per_million_out']:.4f} per million out; cached-token fields: {v['cached_input_tokens'] or 'none'}, cache writes: {v['cache_write_tokens'] or 'none'}." for k, v in SR.items()) + " Anthropic's list price for Haiku 4.5 is $1 in and $5 out per million, the price on the first run. Every span up to 23:17 UTC on 12 December carries that price and every span from 04:42 on 13 December the lower one, whatever the run (<a href=\"verify\">/verify</a> lists each environment's price and time span). No span in either run carries cached tokens, so the difference is in the price Sentry applied, not in the tokens. The post compares both runs at list price. The token counts themselves come from Anthropic's response usage: aider talks to the model through LiteLLM's Anthropic provider, whose stream carries Anthropic's usage (message_start and message_delta), and every call includes the gateway's fixed 91-token preamble.</p>")
if LS: sec("Live runs on this page, as Sentry recorded them", f"<p>analysis/live_stats.py reads the spans of environment <code>live-aider</code> (aider under sentry_aider.py on this page's Run it live button) from Sentry's API, at {h(LS['at'])}: <b>{LS['runs']}</b> live runs, <b>{LS['with_any_hidden_call']}</b> with at least one call aider never shows, {LS['with_commit_message']} with a commit message, {LS['with_summary']} with a chat summary. A run where the model makes no edit has no commit message. That count was saved when this page was built; <a href=\"verify\">/verify</a> reads it again from Sentry now.</p>")
if SSF: sentry_sec(f"The same task lists through fix/aider_counted.py", SSF, fix=True)
SCL = json.loads((D / "sessions_sentry_clear.json").read_text()) if (D / "sessions_sentry_clear.json").exists() else None
if SCL:   # stock aider again, /clear typed after each task (bench/session_sentry.sh with CLEAR=1)
    A2 = SCL["all"]; AP = json.loads((D / "aider_printed.json").read_text())
    lp = lambda v: v["in_tok"] / 1e6 + 5 * v["out_tok"] / 1e6
    cpass = sum(c.get("tasks_passed", 0) for c in AP["clear"].values()); fpass = sum(c.get("tasks_passed", 0) for c in AP["fix"].values())
    rows2 = [[k[1:], int(c["calls"]), int((c["by_kind"].get("summary") or {}).get("calls", 0)), d2(c["aider_said_session_cost"]), d2(c["list_usd"]),
              AP["clear"].get(f"sentry-haiku-clear:{k}", {}).get("tasks_passed", "-"), T(c.get("trace_id"))] for k, c in SCL["chats"].items()]
    sec("The same task lists, stock aider, with /clear after each task", f"<p>bench/session_sentry.sh with <code>CLEAR=1</code> types <code>/clear</code> after each task's <code>/drop</code>, so every task starts with an empty chat history; environment <code>sentry-aider-haiku-clear</code>, read back by analysis/sessions_sentry.py. Totals: aider printed <b>{d2(A2['aider_said_session_cost'])}</b>, Sentry's token counts at Haiku's list price <b>{d2(A2['list_usd'])}</b> (against {d2(SSN['all']['sentry_cost_usd'])} for the chats that kept their history). By part of aider: " + "; ".join(f"{h(k)}: {v['calls']:.0f} calls, {d2(lp(v))}" for k, v in sorted(A2['by_kind'].items(), key=lambda x: -lp(x[1]))) + f". Tasks whose tests pass after the chat: <b>{cpass}</b> of 96, against {fpass} in the rerun through the wrapper, which keeps the history (runs/sentry-aider-haiku-clear/rescore.txt: the end-of-chat check was rerun because the machine's /tmp filled up and emptied the saved test files; the chats themselves ran their tests normally). Sentry's own cost field on these spans reads {d2(A2['sentry_cost_usd'])}: on 14 December Sentry priced this model at $1.10 and $5.50 per million (see /verify).</p>" +
        table(["Chat", "Model calls", "Summary calls", "aider printed", "Sentry's tokens at list price", "Tasks passing", "Sentry spans"], rows2))
SUO = json.loads((D / "summary_outcomes.json").read_text()) if (D / "summary_outcomes.json").exists() else None
if SUO:   # what aider did with each summary: stock run 3 against the same run with fix/aider_summaries.py
    _AP = json.loads((D / "aider_printed.json").read_text())
    _R3 = json.loads((D / "sessions_sentry_r3.json").read_text()); _KP = json.loads((D / "sessions_sentry_keep.json").read_text())
    _lp = lambda v: v["in_tok"] / 1e6 + 5 * v["out_tok"] / 1e6
    _o3, _ok = SUO["sentry-aider-haiku-r3"], SUO["sentry-aider-haiku-keep"]
    _srow = []
    for k in sorted(_R3["chats"], key=lambda x: int(x[1:])):
        a, b = _R3["chats"][k], _KP["chats"].get(k, {})
        o3, ok = _o3["chats"].get(f"sentry-haiku-r3:{k}", {}), _ok["chats"].get(f"sentry-haiku-keep:{k}", {})
        _srow.append([k[1:], int((a["by_kind"].get("summary") or {}).get("calls", 0)), o3.get("summary thrown away", 0), sum(o3.values()), d2(a["list_usd"]), _AP["stock3"].get(f"sentry-haiku-r3:{k}", {}).get("tasks_passed", "-"),
                      int((b.get("by_kind", {}).get("summary") or {}).get("calls", 0)), ok.get("summary used", 0), sum(ok.values()), d2(b.get("list_usd", 0)), _AP["keep"].get(f"sentry-haiku-keep:{k}", {}).get("tasks_passed", "-")])
    _t3, _tk = sum(_o3["by_outcome"].values()), sum(_ok["by_outcome"].values())
    sec("What aider does with the summaries it pays for", f"<p>aider 0.86.2 summarizes a long chat history in a background thread and swaps the summary in at <code>Coder.summarize_end</code> only if <code>done_messages</code> is still exactly the list it summarized. <code>Coder.move_back_cur_messages</code> starts that thread and then appends the edit notice to <code>done_messages</code>, and the next task adds more before <code>summarize_end</code> compares, so the comparison fails and the summary is dropped. sentry_aider.py records each outcome as a span (op <code>aider.summary_result</code>, named <b>summary used</b>, <b>summary thrown away</b> or <b>summary failed</b>, with the history length before and after), read back by analysis/summary_outcomes.py. Stock aider, run 3 (environment <code>sentry-aider-haiku-r3</code>): aider started {_o3.get('summary_runs', 0)} summaries ({_o3.get('summary_calls', 0)} model calls); the last one in each chat was still running when the chat closed, and of the other {_t3}, <b>{_o3['by_outcome'].get('summary thrown away', 0)}</b> were thrown away; {_R3['all']['by_kind']['summary']['calls']:.0f} summary calls, {d2(_lp(_R3['all']['by_kind']['summary']))} at list price. The same task lists with fix/aider_summaries.py (<code>sentry_aider.py --keep-summaries</code>, environment <code>sentry-aider-haiku-keep</code>), which swaps the summary in whenever the summarized messages are still the start of the history: <b>{_ok['by_outcome'].get('summary used', 0)} of {_tk}</b> used, {_KP['all']['by_kind']['summary']['calls']:.0f} summary calls. Totals at list price: {d2(_R3['all']['list_usd'])} stock, <b>{d2(_KP['all']['list_usd'])}</b> with the fix; tasks passing {sum(c.get('tasks_passed', 0) for c in _AP['stock3'].values())} and {sum(c.get('tasks_passed', 0) for c in _AP['keep'].values())} of 96. The two runs ran side by side on 15 December. A second pair the same morning: stock (environment <code>sentry-aider-haiku-r4</code>) {SUO['sentry-aider-haiku-r4']['by_outcome'].get('summary thrown away', 0)} of {sum(SUO['sentry-aider-haiku-r4']['by_outcome'].values())} thrown away, {d2(json.loads((D / 'sessions_sentry_r4.json').read_text())['all']['list_usd'])} at list price, {sum(c.get('tasks_passed', 0) for c in _AP['stock4'].values())} of 96 tasks passing; with the fix (<code>sentry-aider-haiku-keep2</code>) {SUO['sentry-aider-haiku-keep2']['by_outcome'].get('summary used', 0)} of {sum(SUO['sentry-aider-haiku-keep2']['by_outcome'].values())} used, {d2(json.loads((D / 'sessions_sentry_keep2.json').read_text())['all']['list_usd'])}, {sum(c.get('tasks_passed', 0) for c in _AP['keep2'].values())} passing.</p>" +
        table(["Chat", "Summary calls (stock)", "Thrown away", "Outcomes", "List price (stock)", "Tasks passing (stock)", "Summary calls (fix)", "Used", "Outcomes", "List price (fix)", "Tasks passing (fix)"], _srow))
OCJ = json.loads((D / "sessions_opencode.json").read_text()) if (D / "sessions_opencode.json").exists() else None
if OCJ:   # opencode on the same twelve task lists (bench/study_opencode.sh, analysis/opencode_sessions.py)
    O_ = OCJ["all"]
    orows = [[k[1:], c["calls"], (c["by_kind"].get("title") or {}).get("calls", 0), d2(c["opencode_printed_usd"]), d2(c["relay_usd"]), d2(c["hidden_usd"]),
              "yes" if (lambda a, t: (a["in_tok"], a["cache_w"], a["cache_r"], a["out_tok"]) == (t.get("in"), t.get("w"), t.get("r"), t.get("out")))(c["by_kind"]["agent_step"], c["opencode_tokens"]) else "no",
              f"{c['tasks_passed']} of {c['tasks']}"] for k, c in OCJ["chats"].items()]
    sec("The same task lists in opencode", f"<p>bench/study_opencode.sh runs opencode 1.19.6 on the same twelve task lists, one opencode session per chat and one <code>opencode run</code> per task, with Claude Haiku 4.5 through bench/anthropic_relay.py, which records the usage of every call and sends it to Sentry (environment <code>sentry-opencode-haiku</code>, tagged by <code>relay.call_kind</code>). <b>opencode printed</b> is the sum of the cost opencode stored on each assistant message (<code>opencode export</code>); <b>every call</b> prices the relay's usage at Anthropic's prices for Haiku 4.5 ($1/M input, $1.25/M cache write, $0.10/M cache read, $5/M output), the same prices opencode applies. Totals: opencode <b>{d2(O_['opencode_printed_usd'])}</b>, every call <b>{d2(O_['relay_usd'])}</b>; the one call per chat opencode leaves out is its title call ({O_['hidden_calls']} calls, {d2(O_['hidden_usd'])}). <b>Answer calls match</b> says whether opencode's stored tokens for its answers equal the relay's to the token; in the two chats where they don't, one answer's usage is missing from opencode's record. Tasks passing: {O_['tasks_passed']} of 96.</p>" +
        table(["Chat", "Model calls", "Title calls", "opencode printed", "Every call", "Title calls cost", "Answer calls match", "Tasks passing"], orows))
REP = [(n, e, k, D / f) for n, e, k, f in (("stock aider, first run", "sentry-aider-haiku, sentry-aider-haiku-b", "stock", "sessions_sentry.json"), ("stock aider, second run", "sentry-aider-haiku-r2", "stock2", "sessions_sentry_r2.json"),
       ("through the wrapper", "sentry-aider-haiku-fix3", "fix", "sessions_sentry_fix.json"), ("/clear after each task, first run", "sentry-aider-haiku-clear", "clear", "sessions_sentry_clear.json"), ("/clear after each task, second run", "sentry-aider-haiku-clear-r2", "clear2", "sessions_sentry_clear_r2.json"))]
if all(p.exists() for *_, p in REP):
    APr = json.loads((D / "aider_printed.json").read_text()); rr = []
    for n, e, k, p in REP:
        a_ = json.loads(p.read_text())["all"]; lpz = sum(v["in_tok"] / 1e6 + 5 * v["out_tok"] / 1e6 for v in a_["by_kind"].values())
        tp = [c.get("tasks_passed") for c in APr.get(k, {}).values() if c.get("tasks_passed") is not None]
        rr.append([n, f"<code>{h(e)}</code>", d2(a_["wrapper_said"] if k == "fix" else a_["aider_said_session_cost"]), d2(lpz), int(a_["by_kind"].get("summary", {}).get("calls", 0)), f"{sum(tp)} of 96" if tp else "not kept"])
    sec("Every run of the twelve task lists", "<p>The same 96 tasks (12 chats of 8) each time, on Claude Haiku 4.5. Sentry's token counts are priced at Anthropic's list price ($1 per million in, $5 out) in every row, because Sentry's own price for the model changed between the runs. <b>Tasks passing</b> is the end-of-chat test check in bench/session_sentry.sh; the first stock run's was not kept.</p>" +
        table(["Run", "Sentry environment", "aider printed", "Sentry's tokens at list price", "Summary calls", "Tasks passing"], rr))
sec("One exercise: go-counting", "<p>Input tokens are the sum of <code>gen_ai.usage.input_tokens</code> over the run's model call spans. Hidden means a call aider makes on its own and never shows (here, chat summaries).</p>" +
    table(["Run", "Input tokens", "In hidden calls", "Model calls", "Tests passed", "Sentry"], rows))
# 2. medians and the hidden share
lr = [[k, L[k]["runs"], L[k]["solved"], f(L[k]["median_input_tokens_per_run"]), f(L[k]["input_tokens"]), f(L[k]["hidden_input_tokens"])] for k in ("bare", "aider", "aider-fix", "opencode", "goose")]
a = L["aider"]
big = sorted((r for r in runs if r["harness"] == "aider"), key=lambda r: -r["in_tok"])[:3]
oc_missing = sorted(t for t in RJ["tasks"] if not RJ["runs"].get(t, {}).get("opencode"))
a1s = [r for r in runs if r["harness"] == "aider" and (r.get("rep") or 1) == 1]
a1share = sum(r["hidden_in_tok"] for r in a1s) / sum(r["in_tok"] for r in a1s)
sec(f"All {len(runs)} runs", f"<p>{len(runs)} runs: the first run of every task by every agent ({len(runs) - (a['runs'] - len(a1s))}, the set the post and /verify use) and {a['runs'] - len(a1s)} second runs of aider. The biggest aider runs: " + ", ".join(f"{h(r['task'])} {f(r['in_tok'])} ({T(r['trace_id'])})" for r in big) + f". opencode has no runs for {', '.join(oc_missing)}. On the free NVIDIA endpoint {100 * N['rate_limit_wait_share_all']:.0f}% of call time was spent waiting out 429s (the relay retries them and counts them on each span as <code>relay.upstream_429</code>).</p><p>Median input tokens per run, by agent. aider as installed ran {a['runs']} times: every task once, some a second time. Over all {a['runs']} of its runs aider's hidden share is {f(a['hidden_input_tokens'])} / {f(a['input_tokens'])} = <b>{100 * a['hidden_share_of_input']:.1f}%</b>; over the first run of each of the {len(a1s)} tasks, the figure in the post, it is <b>{100 * a1share:.1f}%</b>.</p>" +
    table(["Agent", "Runs", "Runs where tests passed", "Median input tokens", "All input tokens", "In hidden calls"], lr))
# 3. the fix, paired on the same tasks
pa = {}
for r in runs:
    if r["harness"] in ("aider", "aider-fix") and (r.get("rep") or 1) == 1: pa.setdefault(r["task"], {})[r["harness"]] = r
pairs = sorted((t, v) for t, v in pa.items() if len(v) == 2)
q = P["aider_minus_aider_fix_input_tokens"]
ms, mf = statistics.median(v["aider"]["in_tok"] for _, v in pairs), statistics.median(v["aider-fix"]["in_tok"] for _, v in pairs)
sa, sf = sum(v["aider"]["passed"] for _, v in pairs), sum(v["aider-fix"]["passed"] for _, v in pairs)
fr = [[h(t), f(v["aider"]["in_tok"]) + " " + T(v["aider"]["trace_id"]), yn(v["aider"]), f(v["aider-fix"]["in_tok"]) + " " + T(v["aider-fix"]["trace_id"]), yn(v["aider-fix"]), f(v["aider"]["in_tok"] - v["aider-fix"]["in_tok"])] for t, v in pairs]
sec("The two-settings fix, task by task", f"<p>The same {len(pairs)} tasks, first run of each. Median input tokens: <b>{f(ms)}</b> as installed, <b>{f(mf)}</b> with the two settings. Tests passed on {sa} tasks before and {sf} after. Mean per-task saving {f(q['mean_diff'])} tokens, 95% CI {f(q['ci95'][0])} to {f(q['ci95'][1])} (bootstrap over tasks, analysis/analyse.py).</p>" +
    table(["Task", "As installed", "Passed", "Two settings changed", "Passed", "Saved"], fr))
# 4. broken tool calls
g, o = L["goose"], L["opencode"]
gr, unk_runs = [], 0
for t, hs in sorted(RJ["runs"].items()):
    run = hs.get("goose")
    if not run: continue
    tl = run.get("tools", []); u = sum(1 for x in tl if x.get("kind") == "unknown_tool"); unk_runs += u > 0
    gr.append([h(t), len(tl), sum(1 for x in tl if x.get("err")), u, h(", ".join(sorted({x["tool"] for x in tl if x.get("kind") == "unknown_tool"}))), T(run["result"].get("trace_id"))])
titles = sum(1 for hs in RJ["runs"].values() if hs.get("opencode") and any(c.get("kind") == "title" for c in hs["opencode"]["calls"]))
ocn = sum(1 for hs in RJ["runs"].values() if hs.get("opencode"))
sec("Broken tool calls", f"<p>goose: {g['tool_calls']} tool calls, {g['tool_errors']} failed: {g['tool_error_kinds'].get('unknown_tool', 0)} asked for a tool goose did not offer, {g['tool_error_kinds'].get('command_crashed', 0)} commands crashed. {unk_runs} of {len(gr)} goose runs had at least one. opencode: {o['tool_calls']} tool calls, {o['tool_errors']} failed, and a hidden title call in {titles} of {ocn} runs.</p>" +
    table(["Task", "goose tool calls", "Failed", "Unknown tool", "Asked for", "Sentry"], gr))
# 5. Haiku chats
A, F_ = SH["all"], SF["all"]
tr = {r["task"]: r.get("trace_id") for r in SH["results"]}; trf = {r["task"]: r.get("trace_id") for r in SF["results"]}
ks = sorted((k for k in SH if k.startswith("s") and k[1:].isdigit()), key=lambda k: int(k[1:]))
hn = lambda x: x["by_kind"].get("commit_message", {}).get("n", 0) + x["by_kind"].get("summary", {}).get("n", 0)
hr = [[k[1:], SH[k]["calls"], hn(SH[k]), d2(SH[k]["aider_said_session_cost"]), d4(SH[k]["cost_usd"]), d4(SH[k]["hidden_cost_usd"]), "yes" if SH[k].get("summarizer_failed_at_exit") else "no", T(tr.get(k))] for k in ks]
sec("Earlier: 12 aider chats through a proxy, as openrouter/anthropic/claude-haiku-4-5", f"<p><b>aider said</b> is the last <code>Cost: ... session</code> line aider printed in that chat, for example <code>{h(SH.get('last_lines', ''))}</code>. <b>The API counted</b> is the usage on every span at Haiku's list price, {d2(A['price_in_per_m'])} per million input tokens and {d2(A['price_out_per_m'])} per million output, with the gateway's fixed {A['preamble_tokens_subtracted_per_call']}-token preamble taken out of every call.</p>"
    f"<p>Totals: aider said <b>{d2(A['aider_said_session_cost'])}</b>, the API counted <b>{d2(A['cost_usd'])}</b>, a gap of {d2(A['said_cost_gap_usd'])}. Of that, {d2(A['hidden_cost_usd'])} is the {A['hidden_calls']} hidden calls ({A['by_kind']['commit_message']['n']} commit messages, {A['by_kind']['summary']['n']} summaries), which aider never adds to its total. The other {d2(A['undercount_visible_usd'])} is aider's count of the calls it does show coming out low: the API counted {d2(A['visible_cost_usd'])} for those. The hidden calls took {A['latency_by_kind']['commit_message']['total_s'] + A['latency_by_kind']['summary']['total_s']:.0f} s of model time, next to {A['latency_by_kind']['agent_step']['total_s']:.0f} s for the answers. aider streams without asking for usage, so it estimates tokens itself; on the first call of chat 1 it printed {h(A['first_call_s1']['aider_printed'])} sent, and the API counted {f(A['first_call_s1']['span_in_tok_minus_preamble'])}.</p>" +
    table(["Chat", "Model calls", "Hidden calls", "aider said", "The API counted", "Hidden calls cost", "#3700 lines at quit", "Sentry"], hr))
fr2 = [[k[1:], d2(SF[k]["aider_said_session_cost"]), d4(SF[k]["aider_counted_session_cost"]), d4(SF[k]["cost_with_preamble_usd"]), d4(abs(SF[k]["aider_counted_session_cost"] - SF[k]["cost_with_preamble_usd"])), T(trf.get(k))] for k in ks if k in SF]
sec("The same 12 chats through the wrapper", f"<p>fix/aider_counted.py prints one more line when aider quits: <code>Session cost counting every call</code>. aider's running line comes after each answer, before that answer's commit message and any summary, so it trails the final total. The totals it printed add up to <b>{d2(F_['aider_counted_session_cost'])}</b>; the API's usage for the same calls, with the gateway's preamble left in as the wrapper sees it, comes to <b>{d2(F_['cost_with_preamble_usd'])}</b>. With the preamble taken out of both: {d2(F_['aider_counted_minus_preamble'])} and {d2(F_['cost_usd'])}.</p>" +
    table(["Chat", "aider's running line", "Wrapper printed at quit", "The API counted (preamble in)", "Difference", "Sentry"], fr2))
O = SO["all"]
sec("Without the gateway: gpt-4.1-mini straight to api.openai.com", f"<p>The same task lists with nothing in between: {O.get('hidden_calls')} of {O.get('calls')} calls were hidden. aider's total said {d2(O.get('aider_said_session_cost', 0))}; the usage OpenAI returned came to {d2(O.get('cost_usd', 0))} at list price, {d2(O.get('billed_usd', 0))} after OpenAI's cached-input discount." + ((lambda oa: f" Those figures come from the file the run wrote; Sentry holds {oa['calls']} calls for the same environment, {oa['hidden_calls']} of them hidden, {d2(oa['at_list_price'])} at list price, and that is what /verify reads and the post quotes.")(json.loads((D / "verify_snapshot.json").read_text())["openai_no_gateway"]) if (D / "verify_snapshot.json").exists() else "") + "</p>")
SDA = SDH["all"]; sdk = sorted(k for k in SDH if k.startswith("s") and k[1:].isdigit())
sec(f"aider's native anthropic/ route: {len(sdk)} chats", f"<p>aider run with <code>--model anthropic/claude-haiku-4-5</code>, a name aider knows the price of, through the same gateway's Anthropic-compatible endpoint, on the task lists of chats 1 to {len(sdk)}. <b>aider said</b> is its last session cost line; <b>at list price</b> prices every span's usage at Haiku's uncached list price, as aider does, with the {SDA['preamble_tokens_subtracted_per_call']}-token preamble taken out. Totals: aider said <b>{d2(SDA['aider_said_session_cost'])}</b>, at list price <b>{d2(SDA['cost_usd'])}</b>; {SDA['hidden_calls']} of {SDA['calls']} calls were commit messages or summaries.</p>" +
    table(["Chat", "Model calls", "Hidden calls", "aider said", "At list price"], [[k[1:], SDH[k]["calls"], SDH[k]["hidden_calls"], d2(SDH[k]["aider_said_session_cost"]), d2(SDH[k]["cost_usd"])] for k in sdk]))
page = ("<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Where each number comes from · Unseen calls</title>"
        "<link rel=stylesheet href='style.css'><style>h1{font-size:clamp(1.6rem,3.4vw,2.4rem)}section{margin:2.2rem 0}h2{font-size:1.2rem}td{vertical-align:top}</style>"
        "<main><p><a href='./'>Unseen calls</a></p><h1>Where each number in the post comes from</h1>"
        "<p>Built by analysis/build_claims.py from the same data files this site serves (data/numbers.json, data/runs.json, data/sessions_*.json), which the scripts in analysis/ export from the spans in Sentry. Each Sentry link opens the spans stored for that run, no login needed.</p>"
        + "".join(out) + "</main>")
(Path(__file__).resolve().parent.parent / "web" / "static" / "claims.html").write_text(page)
print(len(page), "bytes", f"pairs={len(pairs)} ms={ms} mf={mf} sa={sa} sf={sf} unk_runs={unk_runs}/{len(gr)} titles={titles}/{ocn}")
