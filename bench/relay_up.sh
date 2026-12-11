#!/usr/bin/env bash
# Starts the relay for the session study. Env: UPSTREAM (OpenAI-compatible base URL), UPSTREAM_KEY, SENTRY_DSN.
set -u; cd "$(dirname "$0")"; ROOT=${ROOT:-$PWD/sess}; mkdir -p $ROOT/out $ROOT/logs
export FORCE_MODEL=${FORCE_MODEL:-claude-haiku-4-5-20251001} RELAY_LOG=$ROOT/out/relay.jsonl SENTRY_ENV=${SENTRY_ENV:-sessions-haiku} UPSTREAM_CONCURRENCY=4
exec uvicorn relay:app --port ${RELAY_PORT:-18977} --log-level warning --app-dir "$PWD"
