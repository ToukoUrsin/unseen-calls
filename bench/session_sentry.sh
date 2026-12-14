#!/usr/bin/env bash
# One stock aider chat session (several tasks, one after another), traced in process by sentry_aider.py. Args: SESSION_ID TASK...
# Env: SENTRY_DSN, SENTRY_ENV, CLEAR=1 to type /clear after each task (a fresh chat history per task), PG (polyglot-benchmark checkout, default /tmp/pg), ANTHROPIC_API_BASE/ANTHROPIC_API_KEY (or the provider aider uses), PY (python with aider + sentry-sdk), COUNT=--count-every-call for the fixed count.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
S=$1; shift
ROOT=${ROOT:-$(cd "$(dirname "$0")" && pwd)/sess}; W=$ROOT/work/$S; rm -rf $W; mkdir -p $W $ROOT/logs $ROOT/out; cd $W
git init -q; git config user.email bench@example.invalid; git config user.name bench; git config index.version 2; git config commit.gpgsign false; git config core.hooksPath /dev/null
: > turns.txt
for t in "$@"; do s=${t//-/_}
  mkdir -p $t; cp -r ${PG:-/tmp/pg}/python/exercises/practice/$t/. $t/
  { echo "/add $t/$s.py"; echo "/read-only $t/${s}_test.py $t/.docs/instructions.md"
    echo "Implement $t/$s.py so the tests in $t/${s}_test.py pass, following $t/.docs/instructions.md. Do not change the test file. Use only the Python standard library."
    echo "/test timeout 300 python3 -m pytest -q -p no:cacheprovider $t/${s}_test.py"
    echo "/drop"; [ -n "${CLEAR:-}" ] && echo "/clear"; } >> turns.txt
done
mv turns.txt ../turns-$S.txt
git add -A; git commit -qm "exercises" || echo COMMIT_FAILED
T=${TMPDIR:-/tmp}
for t in "$@"; do cp $t/${t//-/_}_test.py $T/orig_${S}_$t; done
LANE=${LANE:-sentry-haiku}
t0=$(date +%s)
SENTRY_SESSION_NAME="aider chat $S" SENTRY_CONVERSATION_ID="$LANE:$S" timeout 5400 ${PY:-python3} $HERE/../sentry_aider.py ${COUNT:-} --model ${MODEL:-anthropic/claude-haiku-4-5-20251001} \
  --yes-always --no-check-update --analytics-disable --no-pretty --no-fancy-input --no-show-model-warnings < ../turns-$S.txt > $ROOT/logs/$S.out 2>&1
rc=$?; t1=$(date +%s)
np=0; nf=0; pt=0; mod=0
for t in "$@"; do s=${t//-/_}
  cmp -s $t/${s}_test.py $T/orig_${S}_$t || { mod=$((mod+1)); cp $T/orig_${S}_$t $t/${s}_test.py; }
  r=$(cd $t && timeout 120 python3 -m pytest -q -p no:cacheprovider ${s}_test.py 2>&1 | tail -1)
  a=$(echo "$r" | grep -oE '[0-9]+ passed' | grep -oE '[0-9]+'); b=$(echo "$r" | grep -oE '[0-9]+ (failed|error)' | grep -oE '^[0-9]+' | head -1)
  a=${a:-0}; b=${b:-0}; np=$((np+a)); nf=$((nf+b)); [ $b = 0 ] && [ $a -gt 0 ] && pt=$((pt+1))
  echo "$S $t $r" >> $ROOT/logs/results.txt
done
self=$(grep -hoE 'Tokens: [0-9.]+k? sent, [0-9.]+k? received' $ROOT/logs/$S.out | tr '\n' '|')
commits=$(git rev-list --count HEAD)
echo "{\"session\":\"$S\",\"tasks\":$#,\"tasks_passed\":$pt,\"tests_passed\":$np,\"tests_failed\":$nf,\"exit_code\":$rc,\"harness_wall_s\":$((t1-t0)),\"git_commits\":$commits,\"task\":\"$*\",\"self_report\":\"$self\"}" >> $ROOT/out/results.jsonl
echo >> $ROOT/out/results.jsonl
echo "== $S rc=$rc wall=$((t1-t0)) tasks_passed=$pt/$# commits=$commits"
