#!/usr/bin/env bash
# The summary bug on a second model: stock aider and aider with --keep-summaries, side by side, on NVIDIA's free
# Nemotron (nvidia/nemotron-3.5-lightning-30b-a3b at integrate.api.nvidia.com, reasoning off), chats s1..s6 of
# study_sentry.sh with the same task lists. aider has no metadata for this model, so its chat history budget is 1,024
# tokens (summaries start early and often). Each chat is traced in process by sentry_aider.py (session_sentry.sh):
# environments sentry-aider-nemo-stock / sentry-aider-nemo-keep, conversation ids nemo-stock:sN / nemo-keep:sN.
# Reasoning off: nemo_no_think.yml (aider model settings) sends chat_template_kwargs {"enable_thinking": false} in
# extra_body, as relay/relay.py does with NO_THINK=1; no relay. --no-stream, as web/server.py runs aider live.
# Env: SENTRY_DSN, NVIDIA_API_KEY, OUT (default ./sess_nemo), PY (python with aider 0.86.2 + sentry-sdk), PG, ONLY="s1 s2"
# Two chats per arm at a time (four aider processes) to stay under the free endpoint's rate limit.
set -u
cd "$(dirname "$0")"; OUT=${OUT:-$PWD/sess_nemo}
export OPENAI_API_KEY=$NVIDIA_API_KEY OPENAI_API_BASE=${OPENAI_API_BASE:-https://integrate.api.nvidia.com/v1}
export MODEL=${MODEL:-openai/nvidia/nemotron-3.5-lightning-30b-a3b} AIDER_MODEL_SETTINGS_FILE=$PWD/nemo_no_think.yml AIDER_STREAM=false
declare -A T=(
 [s1]="wordy bowling grep list-ops phone-number pig-latin food-chain transpose"
 [s2]="book-store connect dominoes forth go-counting grade-school hangman proverb"
 [s3]="react robot-name affine-cipher tree-building two-bucket variable-length-quantity zebra-puzzle zipper"
 [s4]="rest-api wordy bottle-song zebra-puzzle dominoes phone-number hangman tree-building"
 [s5]="food-chain book-store robot-name pov poker go-counting grep list-ops"
 [s6]="grade-school two-bucket affine-cipher dot-dsl sgf-parsing react bowling connect")
arm() {  # ARM SESSION: one chat of one arm, in its own ROOT and TMPDIR (session_sentry.sh keeps test copies in TMPDIR)
  local a=$1 s=$2 R=$OUT/${ENV_PREFIX:-sentry-aider-nemo}-$1; mkdir -p $R/out $R/logs $R/tmp
  ROOT=$R TMPDIR=$R/tmp SENTRY_ENV=${ENV_PREFIX:-sentry-aider-nemo}-$a LANE=nemo-$a COUNT=$([ $a = keep ] && echo --keep-summaries) \
    ./session_sentry.sh $s ${TASKS:-${T[$s]}} > $R/logs/$s.sh.out 2>&1
}
set -- ${ONLY:-s1 s2 s3 s4 s5 s6}
while [ $# -gt 0 ]; do
  for s in $1 ${2:-}; do [ -n "$s" ] && { arm stock $s & sleep 5; arm keep $s & sleep 5; }; done
  wait; shift; [ $# -gt 0 ] && shift
done
cat $OUT/*/logs/s*.sh.out | grep "^=="
