# Unseen calls

Traces unmodified coding agents (aider, opencode, goose) into Sentry Agent Tracing, including the model calls their users never see.

**Live:** https://hk-sentry-2026-12-02.fly.dev

## The number

On the same Exercism Python tasks and the same open-weight model, aider as installed sent a median of 49,791 input tokens per task; 57% of all its input tokens went to background history summaries the user is never shown. With two settings (a model metadata file with the real context window, and `--no-detect-urls`) the median is 2,852, about 17x less. Paired by task, the difference is 137,052 tokens per task (95% bootstrap CI 74,113 to 217,004, n=34).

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

## On a model aider knows

The number above needs a model aider doesn't know (it then assumes a 1,024-token chat history). So `bench/session.sh` runs stock aider on Claude Haiku 4.5, whose context window and price aider knows, with git on: three chats of eight tasks each, one task after another in the same chat (18 of 24 tasks passed). 73 of 113 calls were hidden (39 commit messages, 34 summaries), 17% of input tokens. aider's own running cost said $1.05; the API's token counts at list price ($1/M in, $5/M out) come to $1.55: $0.27 hidden calls, $0.23 aider estimating tokens for streamed answers. All 3 chats ended with the error from aider issue #3700. The gateway in front of the model adds a fixed 91-token preamble to every call (measured); it is subtracted.

    ./bench/study.sh    # relay + three aider chats; then
    python3 analysis/sessions.py runs/sessions-haiku > web/static/data/sessions_haiku.json

## Time and cost

Median time per run: bare 4.9 min · aider 8.1 min · aider, two settings 5.1 min · opencode 11.7 min · goose 20.8 min. 63% of the time inside model calls was the relay waiting out the free endpoint's 429s (queue and backoff time are on each span). The endpoint is free, so `analyse.py` prices the tokens at OpenRouter's list price for it ($0.025 per million input tokens, $0.10 per million output, read 2026-12-11): all 181 runs $0.84; aider $0.30, of which its hidden summaries $0.13.

## How it works

`relay/relay.py` is an OpenAI-compatible proxy (Starlette + sentry-sdk). Point an agent's base URL at it. For every run it opens a Sentry transaction with a `gen_ai.invoke_agent` span; every model request becomes a `gen_ai.chat` span with model, token usage and the full input and output messages; every tool the model asks for becomes a `gen_ai.execute_tool` span that closes when the result comes back (failed if the tool did not exist, the command crashed, or the arguments are not valid JSON; see `relay/toolerr.py`). Requests that match a harness's summary or title prompt get `relay.call_kind` and a span name ending in "not shown to user". 429s from the upstream are retried inside the relay and counted on the span.

`web/` is the live page: every recorded run as a waterfall per lane, hidden calls in red, and a button that starts one live bare vs aider run whose calls stream onto the page as they reach Sentry.

## Real or synthetic

All runs are real: unmodified aider, opencode and goose from their official installers, on 181 runs of Exercism exercises from Aider's polyglot benchmark, through NVIDIA's free endpoint for Nemotron 3.5 Lightning. Token counts come from the model endpoint's usage field, read back from Sentry spans. The live button uses a different hosted model so visitors are not stuck behind the free endpoint's rate limits.

## Limits

Two models, Python only, mostly one run per lane per task, three Haiku chats. Hidden calls are found by matching prompts, so a harness that changes its summary prompt needs a new pattern. Run times are dominated by the free endpoint's rate limits, so they say little about the harnesses.

Built by Touko Ursin with AI agents (Claude) doing most of the coding. MIT license.

