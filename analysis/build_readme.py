"""Writes README.md from web/static/data/numbers.json so every number in it is the measured one.
python3 analysis/build_readme.py web/static/data/numbers.json > README.md"""
import json, sys, os
N = json.load(open(sys.argv[1])); L = N["lanes"]; P = N["paired"]
SH = json.load(open(os.path.join(os.path.dirname(os.path.abspath(sys.argv[1])), "sessions_haiku.json")))["all"]; SK = SH["by_kind"]
f = lambda x: f"{x:,.0f}"
a, fx, b, oc, gs = L["aider"], L["aider-fix"], L["bare"], L["opencode"], L["goose"]
d = P["aider_minus_aider_fix_input_tokens"]
ratio = a["median_input_tokens_per_run"] / fx["median_input_tokens_per_run"]
K = N["calls_by_kind"]["aider"]; hid, tot = a["hidden_input_tokens"], a["input_tokens"]
row = lambda n, x: f"| {n} | {x['runs']} | {x['solved']} | {f(x['median_input_tokens_per_run'])} |"
TIMES = " · ".join(f"{n} {x['median_wall_s_per_run'] / 60:.1f} min" for n, x in [("bare", b), ("aider", a), ("aider, two settings", fx), ("opencode", oc), ("goose", gs)])
WAIT = 100 * N["rate_limit_wait_share_all"]
COST_ALL = sum(x["cost_usd"] for x in L.values())
PRICE = "$0.025 per million input tokens, $0.10 per million output"
print(f"""# Unseen calls

Traces unmodified coding agents (aider, opencode, goose) into Sentry Agent Tracing, including the model calls their users never see.

**Live:** https://hk-sentry-2026-12-02.fly.dev

## The number

On the same Exercism Python tasks and the same open-weight model, aider as installed sent a median of {f(a['median_input_tokens_per_run'])} input tokens per task; {100 * hid / tot:.0f}% of all its input tokens went to background history summaries the user is never shown. With two settings (a model metadata file with the real context window, and `--no-detect-urls`) the median is {f(fx['median_input_tokens_per_run'])}, about {ratio:.0f}x less. Paired by task, the difference is {f(d['mean_diff'])} tokens per task (95% bootstrap CI {f(d['ci95'][0])} to {f(d['ci95'][1])}, n={d['n']}).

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

## On a model aider knows

The number above needs a model aider doesn't know (it then assumes a 1,024-token chat history). So `bench/session.sh` runs stock aider on Claude Haiku 4.5, whose context window and price aider knows, with git on: three chats of eight tasks each, one task after another in the same chat ({SH['tasks_passed']} of {SH['tasks']} tasks passed). {SH['hidden_calls']} of {SH['calls']} calls were hidden ({SK['commit_message']['n']} commit messages, {SK['summary']['n']} summaries), {100 * SH['hidden_share_in']:.0f}% of input tokens. aider's own running cost said ${SH['aider_said_session_cost']:.2f}; the API's token counts at list price (${SH['price_in_per_m']:.0f}/M in, ${SH['price_out_per_m']:.0f}/M out) come to ${SH['cost_usd']:.2f}: ${SH['hidden_cost_usd']:.2f} hidden calls, ${SH['undercount_visible_usd']:.2f} aider estimating tokens for streamed answers. All {SH['sessions_with_issue_3700_error']} chats ended with the error from aider issue #3700. The gateway in front of the model adds a fixed {SH['preamble_tokens_subtracted_per_call']}-token preamble to every call (measured); it is subtracted.

    ./bench/study.sh    # relay + three aider chats; then
    python3 analysis/sessions.py runs/sessions-haiku > web/static/data/sessions_haiku.json

## Time and cost

Median time per run: {TIMES}. {WAIT:.0f}% of the time inside model calls was the relay waiting out the free endpoint's 429s (queue and backoff time are on each span). The endpoint is free, so `analyse.py` prices the tokens at OpenRouter's list price for it ({PRICE}, read 2026-12-11): all {N['n_runs']} runs ${COST_ALL:.2f}; aider ${a['cost_usd']:.2f}, of which its hidden summaries ${a['hidden_cost_usd']:.2f}.

## How it works

`relay/relay.py` is an OpenAI-compatible proxy (Starlette + sentry-sdk). Point an agent's base URL at it. For every run it opens a Sentry transaction with a `gen_ai.invoke_agent` span; every model request becomes a `gen_ai.chat` span with model, token usage and the full input and output messages; every tool the model asks for becomes a `gen_ai.execute_tool` span that closes when the result comes back (failed if the tool did not exist, the command crashed, or the arguments are not valid JSON; see `relay/toolerr.py`). Requests that match a harness's summary or title prompt get `relay.call_kind` and a span name ending in "not shown to user". 429s from the upstream are retried inside the relay and counted on the span.

`web/` is the live page: every recorded run as a waterfall per lane, hidden calls in red, and a button that starts one live bare vs aider run whose calls stream onto the page as they reach Sentry.

## Real or synthetic

All runs are real: unmodified aider, opencode and goose from their official installers, on {N['n_runs']} runs of Exercism exercises from Aider's polyglot benchmark, through NVIDIA's free endpoint for Nemotron 3.5 Lightning. Token counts come from the model endpoint's usage field, read back from Sentry spans. The live button uses a different hosted model so visitors are not stuck behind the free endpoint's rate limits.

## Limits

Two models, Python only, mostly one run per lane per task, three Haiku chats. Hidden calls are found by matching prompts, so a harness that changes its summary prompt needs a new pattern. Run times are dominated by the free endpoint's rate limits, so they say little about the harnesses.

Built by Touko Ursin with AI agents (Claude) doing most of the coding. MIT license.
""")
