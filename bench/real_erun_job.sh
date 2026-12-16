#!/usr/bin/env bash
# erun job: install aider 0.86.2 + sentry-sdk, clone sqlparse at the pinned commit, run bench/study_real.sh. MODE=smoke|full
# Runs from a scratch copy laid out as sentry_aider.py, fix/, bench/{study_real.sh,session_real.sh,nemo_no_think.yml,real_tasks.tsv},
# job.sh and a 0600 .secrets (NVIDIA_API_KEY, SENTRY_DSN_AGENT_TRACES) that it sources and deletes:
#   erun --cpu 2 --mem-gb 4 --timeout 150 -- env MODE=full bash job.sh
set -u
cd "$(dirname "$0")"
set -a; . ./.secrets; set +a; rm -f ./.secrets
export SENTRY_DSN=$SENTRY_DSN_AGENT_TRACES
uv venv -q /tmp/av -p 3.12 && uv pip install -q -p /tmp/av aider-chat==0.86.2 sentry-sdk==2.78.0 pytest || exit 3
export PATH=/tmp/av/bin:$PATH PY=/tmp/av/bin/python SP=/tmp/sp
git clone -q https://github.com/andialbrecht/sqlparse /tmp/sp && git -C /tmp/sp checkout -q 7d5bbe37a381913c2e86c135833ce4329c642cd0 || exit 4
python -c "import aider, sentry_sdk; print('aider', aider.__version__, 'sentry-sdk', sentry_sdk.VERSION)"
( while sleep 300; do echo "[$(date -u +%H:%M)] rate-limit lines: $(cat sess_real/*/logs/c*.out 2>/dev/null | grep -ciE 'ratelimit|rate.?limit|too many requests') done: $(cat sess_real/*/logs/c*.sh.out 2>/dev/null | grep -c '^==')"; done ) &
MON=$!
if [ "${MODE:-full}" = smoke ]; then ONLY=c1 NTASKS=2 ENV_PREFIX=sentry-aider-real-smoke OUT=$PWD/sess_real bash bench/study_real.sh
else OUT=$PWD/sess_real bash bench/study_real.sh; fi
rc=$?
kill $MON 2>/dev/null
echo "rate-limit lines total: $(cat sess_real/*/logs/c*.out | grep -ciE 'ratelimit|rate.?limit|too many requests')"
for d in sess_real/*/work/*; do [ -d $d/.git ] && git -C $d log --all --format='%h %an %s' -n 40 > $d.gitlog.txt; done
rm -rf sess_real/*/work/*/
exit $rc
