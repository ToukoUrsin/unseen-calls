"""Writes README.md from web/static/data/numbers.json so every number in it is the measured one.
python3 analysis/build_readme.py web/static/data/numbers.json > README.md"""
import json, sys, os
N = json.load(open(sys.argv[1])); L = N["lanes"]; P = N["paired"]
DD = os.path.dirname(os.path.abspath(sys.argv[1]))
SH = json.load(open(os.path.join(DD, "sessions_haiku.json")))["all"]; SK = SH["by_kind"]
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

A proxy that traces every model call a coding agent makes into Sentry Agent Tracing, including the calls the agent never shows you.

**Live:** https://hk-sentry-2026-12-02.fly.dev

Every number below, with the runs it comes from: https://hk-sentry-2026-12-02.fly.dev/claims.html (built by `analysis/build_claims.py` from the data files the site serves).

## What it found

- **aider undercounts its own cost.** Claude Haiku 4.5, a model aider knows, twelve ordinary chats: aider said ${SH['aider_said_session_cost']:.2f}, the API's usage came to ${SH['cost_usd']:.2f}, every chat low. The gap is commit-message and summary calls aider never prices, plus streamed token counts it estimates. `fix/aider_counted.py` adds a total at quit that matches. Details below.
- **On a model aider doesn't know, the same calls cost tokens.** Open-weight model, three open-source agents: aider, opencode, goose and the bare model on the same Exercism exercises, {N['n_runs']} runs on Nemotron 3.5 Lightning straight to NVIDIA's free API. On go-counting the bare model passed with {f(GC['bare']['in_tok'])} input tokens; aider as installed sent {f(GC['aider']['in_tok'])}. aider's median run read {f(a['median_input_tokens_per_run'])} tokens to the bare model's {f(b['median_input_tokens_per_run'])}, and {100 * a['hidden_share_of_input']:.0f}% of it was background summaries. On the same {N['fix_totals']['n_tasks']} tasks two settings bring the median from {f(N['fix_totals']['median_input'][0])} to {f(N['fix_totals']['median_input'][1])}. Details under "Same proxy, three agents, an open-weight model".

## The dollars: aider on Claude Haiku

Twelve chats with stock aider 0.86.2 on Claude Haiku 4.5, a model whose price and context window aider knows, git on, eight tasks per chat from aider's own benchmark ({SH['tasks_passed']} of {SH['tasks']} passed). aider's own running cost said **${SH['aider_said_session_cost']:.2f}**. The API's token counts at list price (${SH['price_in_per_m']:.0f}/M in, ${SH['price_out_per_m']:.0f}/M out) come to **${SH['cost_usd']:.2f}**. Every chat came out low, by {100*SH['said_under_share_min']:.0f}% to {100*SH['said_under_share_max']:.0f}%; resampling the chats puts the overall shortfall at {100*SH['said_under_share_ci95'][0]:.0f}% to {100*SH['said_under_share_ci95'][1]:.0f}% (95% interval).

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

## The fix

`fix/aider_counted.py` wraps aider without changing its files or what it sends: run `python fix/aider_counted.py` with aider's usual arguments, using the Python aider is installed in. It asks for token usage on streamed replies, prices the commit-message and summary calls into aider's session total (aider's settings give Haiku 4.5's weak model a name that isn't in litellm's price table, so they are priced as the main model), and keeps the #3700 summary at quit from failing.

The same twelve chats through it: the total it prints at quit said **${SX['aider_counted_minus_preamble']:.2f}**, the API counted **${SX['cost_usd']:.2f}**, biggest difference in any one chat ${SX['counted_vs_api_max_abs_usd']:.4f}. {SX['sessions_with_issue_3700_error']} of {SX['sessions']} chats printed the #3700 lines.

    LANE=aider-haiku-fix AIDER="python fix/aider_counted.py" ./bench/study.sh
    python3 analysis/sessions.py runs/sessions-haiku-fixed > web/static/data/sessions_haiku_fixed.json

## Same proxy, three agents, an open-weight model

A separate benchmark, in tokens. On the same Exercism Python tasks and the same open-weight model, aider as installed sent a median of {f(a['median_input_tokens_per_run'])} input tokens per task; {100 * hid / tot:.0f}% of all its input tokens went to background history summaries the user is never shown. With two settings (a model metadata file with the real context window, and `--no-detect-urls`) the median on the same {N['fix_totals']['n_tasks']} tasks goes from {f(N['fix_totals']['median_input'][0])} to {f(N['fix_totals']['median_input'][1])}, about {N['fix_totals']['median_input'][0] / N['fix_totals']['median_input'][1]:.0f}x less. Paired by task, the difference is {f(d['mean_diff'])} tokens per task (95% bootstrap CI {f(d['ci95'][0])} to {f(d['ci95'][1])}, n={d['n']}).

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

All runs are real. The Haiku chats are stock aider through an OpenAI-compatible gateway I run, token counts from the API's usage field. The benchmark runs are unmodified aider, opencode and goose from their official installers, on {N['n_runs']} runs of Exercism exercises from Aider's polyglot benchmark, through NVIDIA's free endpoint for Nemotron 3.5 Lightning. Token counts come from the model endpoint's usage field, read back from Sentry spans. The live button runs the same model through the same free endpoint; if it gives no answer within 30 s, the run moves to a larger Nemotron (nemotron-3-ultra-550b-a55b) on the same endpoint and the page names the model. A run can take a few minutes when the endpoint is busy.

## Limits

Two models, Python only, mostly one run per lane per task, twelve Haiku chats. The fix is tested on aider 0.86.2 and this Haiku setup only. Hidden calls are found by matching prompts, so a harness that changes its summary prompt needs a new pattern. Run times are dominated by the free endpoint's rate limits, so they say little about the harnesses.

Built by Touko Ursin with AI agents (Claude) doing most of the coding. MIT license.
""")
