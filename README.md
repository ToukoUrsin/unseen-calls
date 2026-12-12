# Unseen calls

A proxy that traces every model call a coding agent makes into Sentry Agent Tracing, including the calls the agent never shows you.

**Live:** https://hk-sentry-2026-12-02.fly.dev

Every number below, with the runs it comes from: https://hk-sentry-2026-12-02.fly.dev/claims.html (built by `analysis/build_claims.py` from the data files the site serves).

## What it found

- **aider undercounts its own cost.** Claude Haiku 4.5, a model aider knows, twelve ordinary chats: aider said $4.94, the API's usage came to $7.49, every chat low. The gap is commit-message and summary calls aider never prices, plus streamed token counts it estimates. `fix/aider_counted.py` adds a total at quit that matches. Details below.
- **On a model aider doesn't know, the same calls cost tokens.** Open-weight model, three open-source agents: aider, opencode, goose and the bare model on the same Exercism exercises, 181 runs on Nemotron 3.5 Lightning straight to NVIDIA's free API. On go-counting the bare model passed with 1,966 input tokens; aider as installed sent 492,681. aider's median run read 49,791 tokens to the bare model's 1,977, and 57% of it was background summaries. On the same 34 tasks two settings bring the median from 56,713 to 2,852. Details under "Same proxy, three agents, an open-weight model".

## The dollars: aider on Claude Haiku

Twelve chats with stock aider 0.86.2 on Claude Haiku 4.5, a model whose price and context window aider knows, git on, eight tasks per chat from aider's own benchmark (66 of 96 passed). aider's own running cost said **$4.94**. The API's token counts at list price ($1/M in, $5/M out) come to **$7.49**. Every chat came out low, by 28% to 43%; resampling the chats puts the overall shortfall at 32% to 37% (95% interval).

- $1.42 is calls aider never counts: 312 of the 476 calls were commit messages (162) and chat summaries (150) in the background.
- $1.13 is aider counting its own answers low: with streaming on it asks for no usage, so it estimates the tokens itself (first call of chat 1: it printed 8.0k sent, the API counted 10,163).
- All 12 chats ended with the two error lines from aider issue #3700. In the traces they are the last two spans: the same summary request, answered twice. At quit the model answers, then litellm fails handing its logging to a thread pool Python has already shut down, aider takes that as a failed summary and asks again. $0.11 across the 12 chats. `fix/repro_3700.py` reproduces it with a local stand-in model, no aider needed.

The gateway in front of the model adds a fixed 91-token preamble to every call (measured); it is subtracted everywhere.

Reproduce:

    ./bench/study.sh    # relay + twelve aider chats (needs an OpenAI-compatible endpoint and a Sentry DSN, see bench/relay_up.sh)
    python3 analysis/sessions.py runs/sessions-haiku > web/static/data/sessions_haiku.json

Control run: the task lists of chats 1 to 6 again, on aider's native Anthropic route (`--model anthropic/claude-haiku-4-5`, a name aider has its own price for) instead of the openrouter/ name. aider said **$2.19**, the API counted **$4.60**; 147 of 229 calls were commit messages and summaries ($1.90), and aider's visible token counts were 1.24x low. `bench/anthropic_relay.py` is the counting proxy for this route.

    UPSTREAM=<Anthropic-compatible base URL> UPSTREAM_KEY=... FORCE_MODEL=claude-haiku-4-5-20251001 SENTRY_DSN=... RELAY_LOG=bench/sess_direct/out/relay.jsonl uvicorn anthropic_relay:app --port 18978 --app-dir bench
    ROOT=$PWD/bench/sess_direct ./bench/session_direct.sh s1 wordy bowling grep list-ops phone-number pig-latin food-chain transpose
    python3 analysis/sessions_direct.py runs/sessions-haiku-direct web/static/data/sessions_haiku_direct.json

No gateway: the same twelve task lists on gpt-4.1-mini, aider straight to api.openai.com through relay/relay.py. 264 of 433 calls were commit messages and summaries, none of them in aider's total: aider said **$1.39**, the calls come to **$2.16** at list price. aider's token counts were right this time (3.11M vs 3.11M printed). OpenAI's automatic prompt caching, which aider doesn't price either, brings the cost at OpenAI's prices down to $1.52. `runs/sessions-openai/relay.jsonl` is rebuilt from the spans in Sentry with `analysis/from_sentry.py`.

    ROOT=$PWD/bench/sess_oai UPSTREAM=https://api.openai.com/v1 UPSTREAM_KEY=... FORCE_MODEL=gpt-4.1-mini SENTRY_ENV=sessions-openai ./bench/relay_up.sh
    ROOT=$PWD/bench/sess_oai ./bench/session_oai.sh s1 wordy bowling grep list-ops phone-number pig-latin food-chain transpose
    python3 analysis/sessions_oai.py runs/sessions-openai web/static/data/sessions_openai.json

## The fix

`fix/aider_counted.py` wraps aider without changing its files or what it sends: run `python fix/aider_counted.py` with aider's usual arguments, using the Python aider is installed in. It asks for token usage on streamed replies, prices the commit-message and summary calls into aider's session total (aider's settings give Haiku 4.5's weak model a name that isn't in litellm's price table, so they are priced as the main model), and keeps the #3700 summary at quit from failing.

The same twelve chats through it: the total it prints at quit said **$6.90**, the API counted **$6.90**, biggest difference in any one chat $0.0001. 0 of 12 chats printed the #3700 lines.

    LANE=aider-haiku-fix AIDER="python fix/aider_counted.py" ./bench/study.sh
    python3 analysis/sessions.py runs/sessions-haiku-fixed > web/static/data/sessions_haiku_fixed.json

## Same proxy, three agents, an open-weight model

A separate benchmark, in tokens. On the same Exercism Python tasks and the same open-weight model, aider as installed sent a median of 49,791 input tokens per task; 57% of all its input tokens went to background history summaries the user is never shown. With two settings (a model metadata file with the real context window, and `--no-detect-urls`) the median on the same 34 tasks goes from 56,713 to 2,852, about 20x less. Paired by task, the difference is 137,052 tokens per task (95% bootstrap CI 74,113 to 217,004, n=34).

| lane | runs | tests passed | median input tokens |
|---|---|---|---|
| bare model, no harness | 34 | 19 | 1,977 |
| aider, as installed | 50 | 34 | 49,791 |
| aider, two settings | 34 | 21 | 2,852 |
| opencode | 29 | 23 | 108,189 |
| goose | 34 | 25 | 88,722 |

Tool calls: goose 315, of which 78 failed (70 asked for a tool that does not exist, mostly `read_resource` instead of `extensionmanager__read_resource`); opencode 243, of which 4 failed.

Reproduce: `bench/run.sh` (needs an OpenAI-compatible endpoint and a Sentry DSN; see the env lines at its top), then

    SENTRY_AUTH_TOKEN=... python3 analysis/from_sentry.py sweep-2 runs/sweep-2/out   # per-run results rebuilt from the Sentry spans
    python3 analysis/analyse.py runs/sweep-2/out > web/static/data/numbers.json

## Time and cost

Median time per run: bare 4.9 min · aider 8.1 min · aider, two settings 5.1 min · opencode 11.7 min · goose 20.8 min. 63% of the time inside model calls was the relay waiting out the free endpoint's 429s (queue and backoff time are on each span). The endpoint is free, so `analyse.py` prices the tokens at OpenRouter's list price for it ($0.025 per million input tokens, $0.10 per million output, read 2026-12-11): all 181 runs $0.84; aider $0.30, of which its hidden summaries $0.13.

## How it works

`relay/relay.py` is an OpenAI-compatible proxy (Starlette + sentry-sdk). Point an agent's base URL at it. For every run it opens a Sentry transaction with a `gen_ai.invoke_agent` span; every model request becomes a `gen_ai.chat` span with model, token usage and the full input and output messages; every tool the model asks for becomes a `gen_ai.execute_tool` span that closes when the result comes back (failed if the tool did not exist, the command crashed, or the arguments are not valid JSON; see `relay/toolerr.py`). Requests that match a harness's summary or title prompt get `relay.call_kind` and a span name ending in "not shown to user". 429s from the upstream are retried inside the relay and counted on the span.

`web/` is the live page: every recorded run as a waterfall per lane, hidden calls in red, and a button that starts one live bare vs aider run whose calls stream onto the page as they reach Sentry.

## Real or synthetic

All runs are real. The Haiku chats are stock aider through an OpenAI-compatible gateway I run, token counts from the API's usage field. The benchmark runs are unmodified aider, opencode and goose from their official installers, on 181 runs of Exercism exercises from Aider's polyglot benchmark, through NVIDIA's free endpoint for Nemotron 3.5 Lightning. Token counts come from the model endpoint's usage field, read back from Sentry spans. The live button runs the same model through the same free endpoint; if it gives no answer within 30 s, the run moves to a larger Nemotron (nemotron-3-ultra-550b-a55b) on the same endpoint and the page names the model. A run can take a few minutes when the endpoint is busy.

## Limits

Two models, Python only, mostly one run per lane per task, twelve Haiku chats. The fix is tested on aider 0.86.2 and this Haiku setup only. Hidden calls are found by matching prompts, so a harness that changes its summary prompt needs a new pattern. Run times are dominated by the free endpoint's rate limits, so they say little about the harnesses.

Built by Touko Ursin with AI agents (Claude) doing most of the coding. MIT license.

