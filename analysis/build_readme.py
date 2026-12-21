"""Writes README.md from web/static/data/numbers.json so every number in it is the measured one.
python3 analysis/build_readme.py web/static/data/numbers.json > README.md"""
import json, sys, os
N = json.load(open(sys.argv[1])); L = N["lanes"]; P = N["paired"]
DD = os.path.dirname(os.path.abspath(sys.argv[1]))
VS = json.load(open(os.path.join(DD, "verify_snapshot.json")))["nemotron_sweep"]
SH = json.load(open(os.path.join(DD, "sessions_haiku.json")))["all"]; SK = SH["by_kind"]
SS = json.load(open(os.path.join(os.path.dirname(os.path.abspath(sys.argv[1])), "sessions_sentry.json")))["all"]
_fxp = os.path.join(os.path.dirname(os.path.abspath(sys.argv[1])), "sessions_sentry_fix.json")
FXA = json.load(open(_fxp))["all"] if os.path.exists(_fxp) else None
_CL = json.load(open(os.path.join(DD, "sessions_sentry_clear.json")))["all"]; _AP = json.load(open(os.path.join(DD, "aider_printed.json")))
_CLP = sum(c.get("tasks_passed", 0) for c in _AP["clear"].values()); _FXP = sum(c.get("tasks_passed", 0) for c in _AP["fix"].values())
_SO = json.load(open(os.path.join(DD, "summary_outcomes.json")))
_R3 = json.load(open(os.path.join(DD, "sessions_sentry_r3.json")))["all"]; _KP = json.load(open(os.path.join(DD, "sessions_sentry_keep.json")))["all"]
_SO3T = _SO["sentry-aider-haiku-r3"]["by_outcome"].get("summary thrown away", 0); _SO3N = sum(_SO["sentry-aider-haiku-r3"]["by_outcome"].values())
_SOKU = _SO["sentry-aider-haiku-keep"]["by_outcome"].get("summary used", 0); _SOKN = sum(_SO["sentry-aider-haiku-keep"]["by_outcome"].values())
_APX = json.load(open(os.path.join(DD, "aider_printed.json"))); _R3P = sum(c.get("tasks_passed", 0) for c in _APX["stock3"].values()); _KPP = sum(c.get("tasks_passed", 0) for c in _APX["keep"].values())
_R4 = json.load(open(os.path.join(DD, "sessions_sentry_r4.json")))["all"]; _KP2 = json.load(open(os.path.join(DD, "sessions_sentry_keep2.json")))["all"]
_SO4T = _SO["sentry-aider-haiku-r4"]["by_outcome"].get("summary thrown away", 0); _SO4N = sum(_SO["sentry-aider-haiku-r4"]["by_outcome"].values())
_SOK2U = _SO["sentry-aider-haiku-keep2"]["by_outcome"].get("summary used", 0); _SOK2N = sum(_SO["sentry-aider-haiku-keep2"]["by_outcome"].values())
_R4P = sum(c.get("tasks_passed", 0) for c in _APX["stock4"].values()); _KP2P = sum(c.get("tasks_passed", 0) for c in _APX["keep2"].values())
_OC = json.load(open(os.path.join(DD, "sessions_opencode.json")))["all"] if os.path.exists(os.path.join(DD, "sessions_opencode.json")) else None
_S2 = json.load(open(os.path.join(DD, "sessions_sentry_r2.json")))["all"]; _C2 = json.load(open(os.path.join(DD, "sessions_sentry_clear_r2.json")))["all"]
_LP = lambda a_: sum(v["in_tok"] / 1e6 + 5 * v["out_tok"] / 1e6 for v in a_["by_kind"].values())
_S2P = sum(c.get("tasks_passed", 0) for c in _AP["stock2"].values()); _C2P = sum(c.get("tasks_passed", 0) for c in _AP["clear2"].values())
FXT = (f" Through `fix/aider_counted.py` the same task lists print ${FXA['wrapper_said']:.2f}, and Sentry's token counts for those runs at list price come to ${FXA['list_usd']:.2f}." if FXA and FXA.get("wrapper_said") else "")
FIXSEC = ("" if not FXA else f"""## The fix

`fix/aider_counted.py` wraps aider without changing its files or what it sends: run it with aider's usual arguments, using the Python aider is installed in (`sentry_aider.py --count-every-call` loads it too). It asks for token usage on streamed replies, prices the commit-message and summary calls into aider's session total, prices every call as prompt tokens x input price + completion tokens x output price at list price (when it does get usage with prompt-cache fields, stock aider adds cache writes on top of litellm's prompt_tokens, which already include them), and when Python has shut down litellm's thread pool at quit it runs litellm's logging in the calling thread instead of failing, which ends the #3700 double summary and lets Sentry's callback record that call.

The same {FXA['chats']} task lists through it, traced by Sentry (environment `sentry-aider-haiku-fix3`): the totals it printed at quit come to **${FXA['wrapper_said']:.2f}**; Sentry's token counts for those runs at Haiku's list price come to **${FXA['list_usd']:.2f}**, biggest difference in any one chat ${FXA['max_chat_diff']:.4f}. {FXA['chats_with_3700']} of {FXA['chats']} chats printed the #3700 lines and Sentry filed {len(FXA['sentry_errors'])} RuntimeError events for them. Both runs are priced the same way, Sentry's token counts at Anthropic's list price; the price per token Sentry itself applied on each run is on the claims page.

    COUNT=--count-every-call SENTRY_ENV=sentry-aider-haiku-fix3 ROOT=... ./bench/study_sentry.sh
    python3 analysis/sessions_sentry.py sentry-aider-haiku-fix3 LOGS_DIR web/static/data/sessions_sentry_fix.json

Cutting the hidden calls, rather than counting them: the same {FXA['chats']} task lists with stock aider and `/clear` typed after each task, so each task starts with an empty chat history (environment `sentry-aider-haiku-clear`). Sentry's token counts at list price come to **${_CL['list_usd']:.2f}** (against ${SS['sentry_cost_usd']:.2f} with the history kept), with {_CL['by_kind']['summary']['calls']:.0f} summary calls instead of {SS['by_kind']['summary']['calls']:.0f}; {_CLP} of 96 tasks pass, against {_FXP} in the wrapper run. aider printed ${_CL['aider_said_session_cost']:.2f}. Second runs of both (environments `sentry-aider-haiku-r2` and `sentry-aider-haiku-clear-r2`): stock aider printed ${_S2['aider_said_session_cost']:.2f} for ${_LP(_S2):.2f} of Sentry's tokens with {_S2P} of 96 tasks passing; with `/clear`, ${_C2['aider_said_session_cost']:.2f} for ${_LP(_C2):.2f} with {_C2P} passing. Every run side by side: the claims page.

    CLEAR=1 SENTRY_ENV=sentry-aider-haiku-clear ROOT=... ./bench/study_sentry.sh

Keeping the summaries: aider 0.86.2 throws away the chat summaries it pays for (`Coder.summarize_end` swaps one in only if the history hasn't changed, and the edit notice and the next task change it before the check). `sentry_aider.py` records each outcome as an `aider.summary_result` span; in stock runs 3 and 4 (environments `sentry-aider-haiku-r3`, `-r4`) Sentry counts **{_SO3T} of {_SO3N}** and **{_SO4T} of {_SO4N} thrown away**. `fix/aider_summaries.py` keeps a summary whenever the summarized messages are still the start of the history: same task lists, twice (environments `sentry-aider-haiku-keep`, `-keep2`): {_SOKU} of {_SOKN} and {_SOK2U} of {_SOK2N} used, **${_LP(_KP):.2f}** and **${_LP(_KP2):.2f}** at list price against ${_LP(_R3):.2f} and ${_LP(_R4):.2f}, {_KPP} and {_KP2P} of 96 tasks passing against {_R3P} and {_R4P}. On a second model (NVIDIA's free Nemotron, six chats per arm, `bench/study_nemo.sh`, environments `sentry-aider-nemo-stock` and `-keep`): {_SO['sentry-aider-nemo-stock']['by_outcome'].get('summary thrown away', 0)} of {sum(_SO['sentry-aider-nemo-stock']['by_outcome'].values())} thrown away against {_SO['sentry-aider-nemo-keep']['by_outcome'].get('summary used', 0)} of {sum(_SO['sentry-aider-nemo-keep']['by_outcome'].values())} used.

    COUNT=--keep-summaries SENTRY_ENV=sentry-aider-haiku-keep LANE=sentry-haiku-keep ROOT=... ./bench/study_sentry.sh
    python3 analysis/summary_outcomes.py web/static/data/summary_outcomes.json
""" + ("" if not _OC else f"""
Is it only aider? The same {FXA['chats']} task lists in opencode 1.19.6 (one session per chat, Haiku 4.5 through `bench/anthropic_relay.py`, which sends every call to Sentry, environment `sentry-opencode-haiku`): opencode's own session costs add up to **${_OC['opencode_printed_usd']:.2f}** and the relay's usage at Anthropic's prices (cache included) to **${_OC['relay_usd']:.2f}**. The only call opencode leaves out is its title call, one per chat ({_OC['hidden_calls']} calls, ${_OC['hidden_usd']:.2f}); {_OC['tasks_passed']} of 96 tasks passed.

    SENTRY_ENV=sentry-opencode-haiku ... uvicorn anthropic_relay:app --port 18978 --app-dir bench    # relay, then:
    OPENCODE=opencode ROOT=... ./bench/study_opencode.sh
    python3 analysis/opencode_sessions.py ROOT web/static/data/sessions_opencode.json
""") + f"""    python3 analysis/sessions_sentry.py sentry-aider-haiku-clear LOGS_DIR web/static/data/sessions_sentry_clear.json

""")
SX = json.load(open(os.path.join(DD, "sessions_haiku_fixed.json")))["all"]
SD = json.load(open(os.path.join(DD, "sessions_haiku_direct.json")))["all"]
SO = json.load(open(os.path.join(DD, "sessions_openai.json")))["all"]
f = lambda x: f"{x:,.0f}"
a, fx, b, oc, gs = L["aider"], L["aider-fix"], L["bare"], L["opencode"], L["goose"]
d = P["aider_minus_aider_fix_input_tokens"]
ratio = a["median_input_tokens_per_run"] / fx["median_input_tokens_per_run"]
K = N["calls_by_kind"]["aider"]; hid, tot = a["hidden_input_tokens"], a["input_tokens"]
row = lambda n, x: f"| {n} | {x['runs']} | {x['solved']} | {f(x['median_input_tokens_per_run'])} |"
TIMES = " · ".join(f"{n} {x['median_wall_s_per_run'] / 60:.1f} min" for n, x in [("bare", b), ("aider", a), ("aider, two settings", fx), ("opencode", oc), ("goose", gs)])
WAIT = 100 * N["rate_limit_wait_share_all"]
COST_ALL = sum(x["cost_usd"] for x in L.values())
GC = {r["harness"]: r for r in N["runs"] if r["task"].endswith("go-counting") and (r.get("rep") or 1) == 1}
PRICE = "$0.025 per million input tokens, $0.10 per million output"
print(f"""# Unseen calls

aider, the open-source coding agent, traced with Sentry Agent Tracing: every model call it makes, including the ones it never shows you, with what each one costs. aider has no tracing of its own (an open request since July 2025: [aider#4360](https://github.com/Aider-AI/aider/issues/4360)); `sentry_aider.py` adds it without changing aider.

**Live:** https://hk-sentry-2026-12-02.fly.dev

Check every number in one command, read live from Sentry's API: `curl -s https://hk-sentry-2026-12-02.fly.dev/verify` (a fresh run with both token totals: `curl -sN https://hk-sentry-2026-12-02.fly.dev/verify/live`; code in `web/verify.py`). Every number below, with the runs it comes from: https://hk-sentry-2026-12-02.fly.dev/claims.html (built by `analysis/build_claims.py` from the data files the site serves).

## What it found

- **aider pays for its chat summaries, then throws them away.** In two stock runs of the same 12 scripted chats on Claude Haiku 4.5, Sentry (span `aider.summary_result`) counted {_SO3T + _SO4T} of {_SO3N + _SO4N} finished summaries thrown away; with the 12-line fix in `fix/aider_summaries.py`, {_SOKU + _SOK2U} of {_SOKN + _SOK2N} used and about half the bill (${_LP(_KP):.2f} and ${_LP(_KP2):.2f} against ${_LP(_R3):.2f} and ${_LP(_R4):.2f}). Details under "The fix" below; `curl -sN https://hk-sentry-2026-12-02.fly.dev/verify/summaries` runs both side by side live.
- **aider undercounts its own cost by about half.** {SS['chats']} scripted aider chats on Claude Haiku 4.5: aider's running total said ${SS['aider_said_session_cost']:.2f}; Sentry, tracing every call, counted ${SS['sentry_cost_usd']:.2f}. ${SS['hidden_cost_usd']:.2f} of the gap is {SS['by_kind']['commit message']['calls']:.0f} commit-message calls and {SS['by_kind']['summary']['calls']:.0f} chat-summary calls aider never prices; the rest is aider estimating its own streamed tokens low: it counts Claude tokens with OpenAI's tokenizer (litellm falls back to it for the model name aider passes), and Anthropic's `count_tokens` finds 1.26x as many on aider's prompts and the exercise files (`analysis/tokenizer_check.py`).{FXT}
- **aider issue #3700 as a Sentry issue.** In {SS['chats_with_3700']} of the {SS['chats']} chats aider printed the two "Summarization failed" lines at quit. Sentry filed the RuntimeError behind them on the traces of the {len({e['trace'] for e in SS['sentry_errors']})} chats whose error reached it, where both summary calls show as sent and answered.
- **On a model aider doesn't know, the same calls cost tokens.** An earlier benchmark through a small relay that sends every model call to Sentry as a span (environment sweep-2; `/verify` reads it back): aider, opencode, goose and the bare model, {N['n_runs']} runs on Nemotron 3.5 Lightning. In the {VS['found_in_sentry']} runs on the live page, read back from Sentry, aider's median run read {f(VS['lanes']['aider']['median_input_tokens_per_run'])} tokens to the bare model's {f(VS['lanes']['bare']['median_input_tokens_per_run'])}, and {100 * VS['lanes']['aider']['hidden_share']:.0f}% of aider's tokens were background summaries.

## How it is traced: sentry_aider.py

`sentry_aider.py` runs aider 0.86.2 unchanged with Sentry's LiteLLM integration (`sentry_sdk.integrations.litellm`), which opens a `gen_ai.chat` span for every model call and puts tokens, prompt, reply and Sentry's cost on it. One gap: a summary call still running when aider quits reaches Sentry without a token count (aider issue #3700); in stock runs 3 and 4 that is 46 of 311 summary calls, so the stock totals are a little low. It adds `gen_ai.invoke_agent` spans for the part of aider that made the call (`aider` for your messages, `aider: commit messages`, `aider: chat summaries`), labels each chat span with `aider.call_kind`, turns edits, git commits, lint and test runs into `gen_ai.execute_tool` spans, and sends exceptions from model calls to Sentry Issues on the same trace. No tracing proxy: Sentry records the calls inside aider (the Haiku chats still went through my API gateway, which adds a fixed preamble; see Real or synthetic).

    pip install git+https://github.com/ToukoUrsin/unseen-calls        # aider-chat 0.86.2 + sentry-sdk + the aider-sentry command
    SENTRY_DSN=... aider-sentry --model anthropic/claude-haiku-4-5-20251001 [aider args]
    SENTRY_DSN=... aider-sentry --count-every-call ...                  # also loads fix/aider_counted.py

From a checkout, `python sentry_aider.py [aider args]` does the same.

Check the numbers without a Sentry login: `python3 analysis/check_claims.py` recomputes them from `runs/sentry-aider-haiku*/spans.jsonl` (every model-call span Sentry recorded for these chats, exported by `analysis/export_spans.py`) and the chats' terminal logs next to them, and exits non-zero if any published number differs.

Reproduce the study: `bench/study_sentry.sh` (twelve chats, three at a time; env in `bench/session_sentry.sh`), then `python3 analysis/sessions_sentry.py ENV LOGS_DIR web/static/data/sessions_sentry.json` reads every number back from Sentry's API. The chats ran through a gateway that adds a fixed 91-token preamble per call (${SS['preamble_usd']:.2f} over all {SS['calls']:.0f} calls); Sentry's costs are its estimate at Haiku's list price, not an invoice.

{FIXSEC}## Earlier: the same twelve task lists through the tracing proxy

These runs named the model `openrouter/anthropic/claude-haiku-4-5`, a name aider has no context-window data for, so aider kept a short chat history and its summaries were small: that is why the totals below are lower than the Sentry-traced run above, which uses aider's own `anthropic/` name. The six-chat control run further down uses that name too and comes out like the Sentry-traced run.

Twelve chats with stock aider 0.86.2 on Claude Haiku 4.5, named `openrouter/anthropic/claude-haiku-4-5` (aider has a price for it but no context-window data, see above), git on, eight tasks per chat from aider's own benchmark ({SH['tasks_passed']} of {SH['tasks']} passed). aider's own running cost said **${SH['aider_said_session_cost']:.2f}**. The API's token counts at list price (${SH['price_in_per_m']:.0f}/M in, ${SH['price_out_per_m']:.0f}/M out) come to **${SH['cost_usd']:.2f}**. Every chat came out low, by {100*SH['said_under_share_min']:.0f}% to {100*SH['said_under_share_max']:.0f}%; resampling the chats puts the overall shortfall at {100*SH['said_under_share_ci95'][0]:.0f}% to {100*SH['said_under_share_ci95'][1]:.0f}% (95% interval).

- ${SH['hidden_cost_usd']:.2f} is calls aider never counts: {SH['hidden_calls']} of the {SH['calls']} calls were commit messages ({SK['commit_message']['n']}) and chat summaries ({SK['summary']['n']}) in the background.
- ${SH['undercount_visible_usd']:.2f} is aider counting its own answers low: with streaming on it asks for no usage, so it estimates the tokens itself (first call of chat 1: it printed {SH['first_call_s1']['aider_printed']} sent, the API counted {SH['first_call_s1']['span_in_tok_minus_preamble']:,}).
- All {SH['sessions_with_issue_3700_error']} chats ended with the two error lines from aider issue #3700. In the traces they are the last two spans: the same summary request, answered twice. At quit the model answers, then litellm fails handing its logging to a thread pool Python has already shut down, aider takes that as a failed summary and asks again. ${SH['exit_summary_pairs_cost_usd']:.2f} across the {SH['exit_summary_pairs']} chats. `fix/repro_3700.py` reproduces it with a local stand-in model, no aider needed.

The gateway in front of the model adds a fixed {SH['preamble_tokens_subtracted_per_call']}-token preamble to every call (measured); it is subtracted everywhere.

Reproduce:

    ./bench/study.sh    # relay + twelve aider chats (needs an OpenAI-compatible endpoint and a Sentry DSN, see bench/relay_up.sh)
    python3 analysis/sessions.py runs/sessions-haiku > web/static/data/sessions_haiku.json

Control run: the task lists of chats 1 to {len(SD['chats'])} again, on aider's native Anthropic route (`--model anthropic/claude-haiku-4-5`, a name aider has its own price for) instead of the openrouter/ name. aider said **${SD['aider_said_session_cost']:.2f}**, the API counted **${SD['cost_usd']:.2f}**; {SD['hidden_calls']} of {SD['calls']} calls were commit messages and summaries (${SD['hidden_cost_usd']:.2f}), and aider's visible token counts were {SD['visible_in_ratio']:.2f}x low. `bench/anthropic_relay.py` is the counting proxy for this route.

    UPSTREAM=<Anthropic-compatible base URL> UPSTREAM_KEY=... FORCE_MODEL=claude-haiku-4-5-20251001 SENTRY_DSN=... RELAY_LOG=bench/sess_direct/out/relay.jsonl uvicorn anthropic_relay:app --port 18978 --app-dir bench
    ROOT=$PWD/bench/sess_direct ./bench/session_direct.sh s1 wordy bowling grep list-ops phone-number pig-latin food-chain transpose
    python3 analysis/sessions_direct.py runs/sessions-haiku-direct web/static/data/sessions_haiku_direct.json

No gateway: the same twelve task lists on gpt-4.1-mini, aider straight to api.openai.com through relay/relay.py. {SO['hidden_calls']} of {SO['calls']} calls were commit messages and summaries, none of them in aider's total: aider said **${SO['aider_said_session_cost']:.2f}**, the calls come to **${SO['cost_usd']:.2f}** at list price. aider's token counts were right this time ({SO['visible_in_tok']/1e6:.2f}M vs {SO['aider_said_sent']/1e6:.2f}M printed). OpenAI's automatic prompt caching, which aider doesn't price either, brings the cost at OpenAI's prices down to ${SO['billed_usd']:.2f}. `runs/sessions-openai/relay.jsonl` is rebuilt from the spans in Sentry with `analysis/from_sentry.py`.

    ROOT=$PWD/bench/sess_oai UPSTREAM=https://api.openai.com/v1 UPSTREAM_KEY=... FORCE_MODEL=gpt-4.1-mini SENTRY_ENV=sessions-openai ./bench/relay_up.sh
    ROOT=$PWD/bench/sess_oai ./bench/session_oai.sh s1 wordy bowling grep list-ops phone-number pig-latin food-chain transpose
    python3 analysis/sessions_oai.py runs/sessions-openai web/static/data/sessions_openai.json

### The wrapper on the proxy runs

An earlier version of `fix/aider_counted.py` (it skipped litellm's logging at quit instead of running it in the calling thread) on the same twelve task lists through the proxy. aider's settings give Haiku 4.5's weak model there the name openrouter/anthropic/claude-haiku-4-5, which isn't in litellm's price table, so those calls are priced as the main model. Through it: the total it prints at quit said **${SX['aider_counted_minus_preamble']:.2f}**, the API counted **${SX['cost_usd']:.2f}**, biggest difference in any one chat ${SX['counted_vs_api_max_abs_usd']:.4f}. {SX['sessions_with_issue_3700_error']} of {SX['sessions']} chats printed the #3700 lines.

    LANE=aider-haiku-fix AIDER="python fix/aider_counted.py" ./bench/study.sh
    python3 analysis/sessions.py runs/sessions-haiku-fixed > web/static/data/sessions_haiku_fixed.json

## An open-weight model aider doesn't know, three agents, through the relay

A separate benchmark, in tokens. On the same Exercism Python tasks and the same open-weight model, aider as installed sent a median of {f(a['median_input_tokens_per_run'])} input tokens per run over all {a['runs']} runs, reruns included ({f(VS['lanes']['aider']['median_input_tokens_per_run'])} over the {VS['lanes']['aider']['runs']} runs on the live page, one per task, which `/verify` reads back from Sentry); {100 * hid / tot:.0f}% of all its input tokens went to background history summaries the user is never shown. With two settings (a model metadata file with the real context window, and `--no-detect-urls`) the median on the same {N['fix_totals']['n_tasks']} tasks goes from {f(N['fix_totals']['median_input'][0])} to {f(N['fix_totals']['median_input'][1])}, about {N['fix_totals']['median_input'][0] / N['fix_totals']['median_input'][1]:.0f}x less. Paired by task, the difference is {f(d['mean_diff'])} tokens per task (95% bootstrap CI {f(d['ci95'][0])} to {f(d['ci95'][1])}, n={d['n']}).

| lane | runs | tests passed | median input tokens |
|---|---|---|---|
{row("bare model, no harness", b)}
{row("aider, as installed", a)}
{row("aider, two settings", fx)}
{row("opencode", oc)}
{row("goose", gs)}

Tool calls: goose {gs['tool_calls']}, of which {gs['tool_errors']} failed ({gs['tool_error_kinds'].get('unknown_tool', 0)} asked for a tool that does not exist, mostly `read_resource` instead of `extensionmanager__read_resource`); opencode {oc['tool_calls']}, of which {oc['tool_errors']} failed.

Reproduce: `bench/run.sh` (needs an OpenAI-compatible endpoint and a Sentry DSN; see the env lines at its top), then

    SENTRY_AUTH_TOKEN=... python3 analysis/from_sentry.py sweep-2 runs/sweep-2/out   # per-run results rebuilt from the Sentry spans
    python3 analysis/analyse.py runs/sweep-2/out > web/static/data/numbers.json

## Time and cost

Median time per run: {TIMES}. {WAIT:.0f}% of the time inside model calls was the relay waiting out the free endpoint's 429s (queue and backoff time are on each span). The endpoint is free, so `analyse.py` prices the tokens at OpenRouter's list price for it ({PRICE}, read 2026-12-11): all {N['n_runs']} runs ${COST_ALL:.2f}; aider ${a['cost_usd']:.2f}, of which its hidden summaries ${a['hidden_cost_usd']:.2f}.

## How it works

`relay/relay.py` is an OpenAI-compatible proxy (Starlette + sentry-sdk). Point an agent's base URL at it. For every run it opens a Sentry transaction with a `gen_ai.invoke_agent` span; every model request becomes a `gen_ai.chat` span with model, token usage and the full input and output messages; every tool the model asks for becomes a `gen_ai.execute_tool` span that closes when the result comes back (failed if the tool did not exist, the command crashed, or the arguments are not valid JSON; see `relay/toolerr.py`). Requests that match a harness's summary or title prompt get `relay.call_kind` and a span name ending in "not shown to user". 429s from the upstream are retried inside the relay and counted on the span.

`web/` is the live page: every recorded run as a waterfall per lane, hidden calls in red, and a button that starts one live bare vs aider run whose calls stream onto the page as they reach Sentry.

## Real or synthetic

All runs are real. The Sentry-traced Haiku chats are stock aider 0.86.2 run in process by `sentry_aider.py` through an Anthropic-compatible gateway I run, which adds a fixed 91-token preamble; token counts are the API's usage as litellm reports it, and no span carries cached-token fields. `analysis/gateway_check.py` checks the gateway: for a fixed text, the input tokens it reports are Anthropic's own `count_tokens` figure (called directly on api.anthropic.com) plus 92, at one and three times the length. The earlier Haiku chats went through the same gateway via the tracing proxy. The benchmark runs are unmodified aider, opencode and goose from their official installers, on {N['n_runs']} runs of Exercism exercises from Aider's polyglot benchmark, through NVIDIA's free endpoint for Nemotron 3.5 Lightning. Token counts come from the model endpoint's usage field, read back from Sentry spans. The live button runs the same model through the same free endpoint; a run starts only if the model answers a one-word probe, and the page says so when it doesn't. A run can take a few minutes when the endpoint is busy.

## Limits

Python only, scripted Exercism task lists, eight tasks per chat. The Haiku study ran the same twelve chats several times (two stock runs beside the summary fix, earlier stock and /clear runs); the summary fix is also tested on a second model (Nemotron, six chats per arm). Everything is aider 0.86.2. In the proxy runs, hidden calls are found by matching prompts, so a harness that changes its summary prompt needs a new pattern; `sentry_aider.py` labels them by the aider function that made the call instead. Run times are dominated by the free endpoint's rate limits, so they say little about the harnesses.

Built by Touko Ursin with AI agents (Claude) doing most of the coding. MIT license.
""")
