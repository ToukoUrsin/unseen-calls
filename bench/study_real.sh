#!/usr/bin/env bash
# The summary bug on a real codebase: stock aider against aider with --keep-summaries, on 24 real bug fixes and small
# features from the history of sqlparse (BSD-3-Clause, pure Python, pinned clone in SP), 6 chats of 4 consecutive tasks
# (bench/real_tasks.tsv, one chat per row group), same tasks both arms. Model and settings as study_nemo.sh: NVIDIA's
# free Nemotron, reasoning off (nemo_no_think.yml), --no-stream, no relay. Traced in process by sentry_aider.py:
# environments sentry-aider-real-stock / sentry-aider-real-keep, conversation ids real-stock:cN / real-keep:cN.
# Env: SENTRY_DSN, NVIDIA_API_KEY, OUT (default ./sess_real), PY, SP, ONLY="c1 c2", NTASKS, ENV_PREFIX, PAR (chats per arm at once, default 3)
set -u
cd "$(dirname "$0")"; OUT=${OUT:-$PWD/sess_real}
export OPENAI_API_KEY=$NVIDIA_API_KEY OPENAI_API_BASE=${OPENAI_API_BASE:-https://integrate.api.nvidia.com/v1}
export MODEL=${MODEL:-openai/nvidia/nemotron-3.5-lightning-30b-a3b} AIDER_MODEL_SETTINGS_FILE=$PWD/nemo_no_think.yml AIDER_STREAM=false
arm() {  # ARM CHAT
  local a=$1 s=$2 R=$OUT/${ENV_PREFIX:-sentry-aider-real}-$1; mkdir -p $R/out $R/logs
  ROOT=$R SENTRY_ENV=${ENV_PREFIX:-sentry-aider-real}-$a LANE=real-$a COUNT=$([ $a = keep ] && echo --keep-summaries) \
    ./session_real.sh $s > $R/logs/$s.sh.out 2>&1
}
set -- ${ONLY:-c1 c2 c3 c4 c5 c6}; P=${PAR:-3}
while [ $# -gt 0 ]; do
  n=0; while [ $# -gt 0 ] && [ $n -lt $P ]; do arm stock $1 & sleep 5; arm keep $1 & sleep 5; shift; n=$((n+1)); done
  wait
done
cat $OUT/*/logs/c*.sh.out | grep "^=="
