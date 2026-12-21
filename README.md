# Unseen calls

aider, the open-source coding agent, traced with Sentry Agent Tracing: every model call it makes, including the ones it never shows you, with what each one costs. aider has no tracing of its own (an open request since July 2025: [aider#4360](https://github.com/Aider-AI/aider/issues/4360)); `sentry_aider.py` adds it without changing aider.

**Live:** https://hk-sentry-2026-12-02.fly.dev

Check the numbers in one command, read live from Sentry's API: `curl -s https://hk-sentry-2026-12-02.fly.dev/verify` (a fresh run with both token totals: `curl -sN https://hk-sentry-2026-12-02.fly.dev/verify/live`; code in `web/verify.py`). Every number below, with the runs it comes from: https://hk-sentry-2026-12-02.fly.dev/claims.html (built by `analysis/build_claims.py` from the data files the site serves).

## What it found

- **aider pays for its chat summaries, then throws them away.** In two stock runs of the same 12 scripted chats on Claude Haiku 4.5, Sentry (span `aider.summary_result`) counted 235 of 235 finished summaries thrown away; with the 12-line fix in `fix/aider_summaries.py`, 88 of 88 used and about half the bill ($5.24 and $4.66 against $9.63 and $10.12). Details under "The fix" below; `curl -sN https://hk-sentry-2026-12-02.fly.dev/verify/summaries` runs both side by side live. In the first two stock runs, made before that span existed, one chat of 24 shows a single big drop (45,904 to 17,086 input tokens), which looks like a summary that was used: aider keeps one if the background thread happens to copy the chat after the edit note lands.
- **aider undercounts its own cost by about half.** 12 scripted aider chats on Claude Haiku 4.5: aider's running total said $5.15; Sentry, tracing every call, counted $10.33. $4.00 of the gap is 160 commit-message calls and 145 chat-summary calls aider never prices; the rest is aider estimating its own streamed tokens low: it counts Claude tokens with OpenAI's tokenizer (litellm falls back to it for the model name aider passes), and Anthropic's `count_tokens` finds 1.26x as many on aider's prompts and the exercise files (`analysis/tokenizer_check.py`). Through `fix/aider_counted.py` the same task lists print $10.09, and Sentry's token counts for those runs at list price come to $10.09.
- **aider issue #3700 as a Sentry issue.** In 10 of the 12 chats aider printed the two "Summarization failed" lines at quit. Sentry filed the RuntimeError behind them on the traces of the 8 chats whose error reached it, where both summary calls show as sent and answered.
- **On a model aider doesn't know, the same calls cost tokens.** An earlier benchmark through a small relay that sends every model call to Sentry as a span (environment sweep-2; `/verify` reads it back): aider, opencode, goose and the bare model, 181 runs on Nemotron 3.5 Lightning. In the 165 runs on the live page, read back from Sentry, aider's median run read 56,713 tokens to the bare model's 1,977, and 58% of aider's tokens were background summaries.
- **It started with aider 0.72.0, on 20 January 2025.** `bench/version_check/run.sh` runs the same short chat on several releases against a local stand-in model (no key, no cost): 0.71.1 used 5 of 5 finished summaries; 0.72.0, 0.86.2 and aider's main branch on 21 December 2026 threw away 5 of 5. The line came in with [this commit](https://github.com/Aider-AI/aider/commit/56506974757bc03c00bc29d1874df00bbf733286). In March 2025 a user reported that the chat history limit "doesn't appear to have any effect" ([#3493](https://github.com/Aider-AI/aider/issues/3493)): the same symptom, though the issue doesn't show the cause.
- **Prompt caching doesn't rescue it.** A third pair of the twelve chats, with caching on at the gateway: 90 of 90 thrown away against 38 of 38 used, and again about half the cost ($15.38 against $8.05 as sent, with one-hour cache entries; $10.35 against $5.55 at the five-minute price). Only 12% of stock aider's input came from the cache, because aider sends the read-only files and the repo map before the chat history.

    bench/version_check/run.sh
    python3 analysis/caching.py runs/haiku-caching/usage.jsonl

**A Sentry monitor now watches for it.** `analysis/create_monitor.py` creates it: it counts `aider.summary_result` spans named "summary thrown away" and opens an issue above 0. It opened one during the caching run's stock chats.

## How it is traced: sentry_aider.py

`sentry_aider.py` runs aider 0.86.2 unchanged with Sentry's LiteLLM integration (`sentry_sdk.integrations.litellm`), which opens a `gen_ai.chat` span for every model call and puts tokens, prompt, reply and Sentry's cost on it. One gap: a summary call still running when aider quits reaches Sentry without a token count (aider issue #3700); in stock runs 3 and 4 that is 46 of 311 summary calls, so the stock totals are a little low. It adds `gen_ai.invoke_agent` spans for the part of aider that made the call (`aider` for your messages, `aider: commit messages`, `aider: chat summaries`), labels each chat span with `aider.call_kind`, turns edits, git commits, lint and test runs into `gen_ai.execute_tool` spans, and sends exceptions from model calls to Sentry Issues on the same trace. No tracing proxy: Sentry records the calls inside aider (the Haiku chats still went through my API gateway, which adds a fixed preamble; see Real or synthetic).

    pip install git+https://github.com/ToukoUrsin/unseen-calls        # aider-chat 0.86.2 + sentry-sdk + the aider-sentry command
    SENTRY_DSN=... aider-sentry --model anthropic/claude-haiku-4-5-20251001 [aider args]
    SENTRY_DSN=... aider-sentry --count-every-call ...                  # also loads fix/aider_counted.py

From a checkout, `python sentry_aider.py [aider args]` does the same.

Check the numbers without a Sentry login: `python3 analysis/check_claims.py` recomputes them from `runs/sentry-aider-haiku*/spans.jsonl` (every model-call span Sentry recorded for these chats, exported by `analysis/export_spans.py`) and the chats' terminal logs next to them, and exits non-zero if any published number differs.

Reproduce the study: `bench/study_sentry.sh` (twelve chats, three at a time; env in `bench/session_sentry.sh`), then `python3 analysis/sessions_sentry.py ENV LOGS_DIR web/static/data/sessions_sentry.json` reads every number back from Sentry's API. The chats ran through a gateway that adds a fixed 91-token preamble per call ($0.04 over all 471 calls); Sentry's costs are its estimate at Haiku's list price, not an invoice.

## The fix

`fix/aider_counted.py` wraps aider without changing its files or what it sends: run it with aider's usual arguments, using the Python aider is installed in (`sentry_aider.py --count-every-call` loads it too). It asks for token usage on streamed replies, prices the commit-message and summary calls into aider's session total, prices every call as prompt tokens x input price + completion tokens x output price at list price (when it does get usage with prompt-cache fields, stock aider adds cache writes on top of litellm's prompt_tokens, which already include them), and when Python has shut down litellm's thread pool at quit it runs litellm's logging in the calling thread instead of failing, which ends the #3700 double summary and lets Sentry's callback record that call.

The same 12 task lists through it, traced by Sentry (environment `sentry-aider-haiku-fix3`): the totals it printed at quit come to **$10.09**; Sentry's token counts for those runs at Haiku's list price come to **$10.09**, biggest difference in any one chat $0.0000. 0 of 12 chats printed the #3700 lines and Sentry filed 0 RuntimeError events for them. Both runs are priced the same way, Sentry's token counts at Anthropic's list price; the price per token Sentry itself applied on each run is on the claims page.

    COUNT=--count-every-call SENTRY_ENV=sentry-aider-haiku-fix3 ROOT=... ./bench/study_sentry.sh
    python3 analysis/sessions_sentry.py sentry-aider-haiku-fix3 LOGS_DIR web/static/data/sessions_sentry_fix.json

Cutting the hidden calls, rather than counting them: the same 12 task lists with stock aider and `/clear` typed after each task, so each task starts with an empty chat history (environment `sentry-aider-haiku-clear`). Sentry's token counts at list price come to **$4.08** (against $10.33 with the history kept), with 19 summary calls instead of 145; 61 of 96 tasks pass, against 57 in the wrapper run. aider printed $2.54. Second runs of both (environments `sentry-aider-haiku-r2` and `sentry-aider-haiku-clear-r2`): stock aider printed $5.22 for $10.37 of Sentry's tokens with 55 of 96 tasks passing; with `/clear`, $2.38 for $3.63 with 62 passing. Every run side by side: the claims page.

    CLEAR=1 SENTRY_ENV=sentry-aider-haiku-clear ROOT=... ./bench/study_sentry.sh

Keeping the summaries: aider 0.86.2 throws away the chat summaries it pays for (`Coder.summarize_end` swaps one in only if the history hasn't changed, and the edit notice and the next task change it before the check). `sentry_aider.py` records each outcome as an `aider.summary_result` span; in stock runs 3 and 4 (environments `sentry-aider-haiku-r3`, `-r4`) Sentry counts **118 of 118** and **117 of 117 thrown away**. `fix/aider_summaries.py` keeps a summary whenever the summarized messages are still the start of the history: same task lists, twice (environments `sentry-aider-haiku-keep`, `-keep2`): 47 of 47 and 41 of 41 used, **$5.24** and **$4.66** at list price against $9.63 and $10.12, 68 and 62 of 96 tasks passing against 61 and 57. On a second model (NVIDIA's free Nemotron, six chats per arm, `bench/study_nemo.sh`, environments `sentry-aider-nemo-stock` and `-keep`): 70 of 70 thrown away against 74 of 74 used. On a real codebase: 24 real bug fixes from sqlparse's history, asked in the words of each commit message (`bench/study_real.sh`, `bench/real_tasks.tsv`, Nemotron, environments `sentry-aider-real-stock` and `-keep`): 35 of 35 finished summaries thrown away against 20 of 20 used, total input 2.2 against 0.8 million tokens; Nemotron fixed 0 and 1 of the 24 either way.

    COUNT=--keep-summaries SENTRY_ENV=sentry-aider-haiku-keep LANE=sentry-haiku-keep ROOT=... ./bench/study_sentry.sh
    python3 analysis/summary_outcomes.py web/static/data/summary_outcomes.json

Is it only aider? The same 12 task lists in opencode 1.19.6 (one session per chat, Haiku 4.5 through `bench/anthropic_relay.py`, which sends every call to Sentry, environment `sentry-opencode-haiku`): opencode's own session costs add up to **$12.34** and the relay's usage at Anthropic's prices (cache included) to **$12.45**. The only call opencode leaves out is its title call, one per chat (12 calls, $0.09); 94 of 96 tasks passed.

    SENTRY_ENV=sentry-opencode-haiku ... uvicorn anthropic_relay:app --port 18978 --app-dir bench    # relay, then:
    OPENCODE=opencode ROOT=... ./bench/study_opencode.sh
    python3 analysis/opencode_sessions.py ROOT web/static/data/sessions_opencode.json
    python3 analysis/sessions_sentry.py sentry-aider-haiku-clear LOGS_DIR web/static/data/sessions_sentry_clear.json

## Earlier runs

The same twelve task lists also ran earlier through the tracing relay, before the in-process integration: [docs/earlier-proxy-runs.md](docs/earlier-proxy-runs.md).

## An open-weight model aider doesn't know, three agents, through the relay

A separate benchmark, in tokens. On the same Exercism Python tasks and the same open-weight model, aider as installed sent a median of 49,791 input tokens per run over all 50 runs, reruns included (56,713 over the 34 runs on the live page, one per task, which `/verify` reads back from Sentry); 57% of all its input tokens went to background history summaries the user is never shown. With two settings (a model metadata file with the real context window, and `--no-detect-urls`) the median on the same 34 tasks goes from 56,713 to 2,852, about 20x less. Paired by task, the difference is 137,052 tokens per task (95% bootstrap CI 74,113 to 217,004, n=34).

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

All runs are real. Dollar figures are token counts times list price; nobody was billed these amounts. The Sentry-traced Haiku chats are stock aider 0.86.2 run in process by `sentry_aider.py` through an Anthropic-compatible gateway I run, which adds a fixed preamble of 91 to 92 tokens; token counts are the API's usage as litellm reports it, and no span carries cached-token fields. `analysis/gateway_check.py` checks the gateway: for a fixed text, the input tokens it reports are Anthropic's own `count_tokens` figure (called directly on api.anthropic.com) plus 92, at one and three times the length. The earlier Haiku chats went through the same gateway via the tracing proxy. The benchmark runs are unmodified aider, opencode and goose from their official installers, on 181 runs of Exercism exercises from Aider's polyglot benchmark, through NVIDIA's free endpoint for Nemotron 3.5 Lightning. Token counts come from the model endpoint's usage field, read back from Sentry spans. The live button runs the same model through the same free endpoint; a run starts only if the model answers a one-word probe, and the page says so when it doesn't. A run can take a few minutes when the endpoint is busy.

## Limits

Python only, scripted Exercism task lists, eight tasks per chat. The Haiku study ran the same twelve chats several times (two stock runs beside the summary fix, earlier stock and /clear runs); the summary fix is also tested on a second model (Nemotron, six chats per arm) and on 24 real sqlparse bug fixes. Everything is aider 0.86.2. In the proxy runs, hidden calls are found by matching prompts, so a harness that changes its summary prompt needs a new pattern; `sentry_aider.py` labels them by the aider function that made the call instead. Run times are dominated by the free endpoint's rate limits, so they say little about the harnesses.

Built by Touko Ursin with AI agents (Claude) doing most of the coding. MIT license.

