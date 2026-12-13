# Earlier runs through the tracing proxy

Before sentry_aider.py traced aider in process, the same twelve task lists ran through a small relay (relay/relay.py) that sends every model call to Sentry. These runs are kept for reference; the post and the README's main numbers come from the in-process runs.

## Earlier: the same twelve task lists through the tracing proxy

These runs named the model `openrouter/anthropic/claude-haiku-4-5`, a name aider has no context-window data for, so aider kept a short chat history and its summaries were small: that is why the totals below are lower than the Sentry-traced run above, which uses aider's own `anthropic/` name. The six-chat control run further down uses that name too and comes out like the Sentry-traced run.

Twelve chats with stock aider 0.86.2 on Claude Haiku 4.5, named `openrouter/anthropic/claude-haiku-4-5` (aider has a price for it but no context-window data, see above), git on, eight tasks per chat from aider's own benchmark (66 of 96 passed). aider's own running cost said **$4.94**. The API's token counts at list price ($1/M in, $5/M out) come to **$7.49**. Every chat came out low, by 28% to 43%; resampling the chats puts the overall shortfall at 32% to 37% (95% interval).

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

### The wrapper on the proxy runs

An earlier version of `fix/aider_counted.py` (it skipped litellm's logging at quit instead of running it in the calling thread) on the same twelve task lists through the proxy. aider's settings give Haiku 4.5's weak model there the name openrouter/anthropic/claude-haiku-4-5, which isn't in litellm's price table, so those calls are priced as the main model. Through it: the total it prints at quit said **$6.90**, the API counted **$6.90**, biggest difference in any one chat $0.0001. 0 of 12 chats printed the #3700 lines.

    LANE=aider-haiku-fix AIDER="python fix/aider_counted.py" ./bench/study.sh
    python3 analysis/sessions.py runs/sessions-haiku-fixed > web/static/data/sessions_haiku_fixed.json

