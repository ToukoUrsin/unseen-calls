#!/usr/bin/env bash
# Control run: the same stock aider chat session, but aider talks to Anthropic directly (anthropic/claude-haiku-4-5);
# anthropic_relay.py only reads the usage on the way. Args: SESSION_ID TASK...
set -u
S=$1; shift
ROOT=${ROOT:-$(cd "$(dirname "$0")" && pwd)/sess}; W=$ROOT/work/$S; rm -rf $W; mkdir -p $W $ROOT/logs; cd $W
git init -q; git config user.email bench@example.invalid; git config user.name bench; git config index.version 2; git config commit.gpgsign false; git config core.hooksPath /dev/null
: > turns.txt
for t in "$@"; do s=${t//-/_}
  mkdir -p $t; cp -r /tmp/pg/python/exercises/practice/$t/. $t/
  { echo "/add $t/$s.py"; echo "/read-only $t/${s}_test.py $t/.docs/instructions.md"
    echo "Implement $t/$s.py so the tests in $t/${s}_test.py pass, following $t/.docs/instructions.md. Do not change the test file. Use only the Python standard library."
    echo "/test timeout 300 python3 -m pytest -q -p no:cacheprovider $t/${s}_test.py"
    echo "/drop"; } >> turns.txt
done
mv turns.txt ../turns-$S.txt
git add -A; git commit -qm "exercises" || echo COMMIT_FAILED
for t in "$@"; do cp $t/${t//-/_}_test.py /tmp/orig_${S}_$t; done
LANE=${LANE:-aider-haiku-direct}; BASE=http://127.0.0.1:${RELAY_PORT:-18978}/a/$LANE/$S
t0=$(date +%s)
ANTHROPIC_API_BASE=$BASE ANTHROPIC_API_KEY=dummy timeout 5400 ${AIDER:-aider} --model anthropic/claude-haiku-4-5 \
  --yes-always --no-check-update --analytics-disable --no-pretty --no-fancy-input --no-show-model-warnings < ../turns-$S.txt > $ROOT/logs/$S.out 2>&1
rc=$?; t1=$(date +%s)
np=0; nf=0; pt=0; mod=0
for t in "$@"; do s=${t//-/_}
  cmp -s $t/${s}_test.py /tmp/orig_${S}_$t || { mod=$((mod+1)); cp /tmp/orig_${S}_$t $t/${s}_test.py; }
  r=$(cd $t && timeout 120 python3 -m pytest -q -p no:cacheprovider ${s}_test.py 2>&1 | tail -1)
  a=$(echo "$r" | grep -oE '[0-9]+ passed' | grep -oE '[0-9]+'); b=$(echo "$r" | grep -oE '[0-9]+ (failed|error)' | grep -oE '^[0-9]+' | head -1)
  a=${a:-0}; b=${b:-0}; np=$((np+a)); nf=$((nf+b)); [ $b = 0 ] && [ $a -gt 0 ] && pt=$((pt+1))
  echo "$S $t $r" >> $ROOT/logs/results.txt
done
self=$(grep -hoE 'Tokens: [0-9.]+k? sent, [0-9.]+k? received' $ROOT/logs/$S.out | tr '\n' '|')
commits=$(git rev-list --count HEAD)
curl -s -X POST localhost:${RELAY_PORT:-18978}/end/$LANE/$S -d "{\"passed\":$([ $pt = $# ] && echo true || echo false),\"tasks\":$#,\"tasks_passed\":$pt,\"tests_passed\":$np,\"tests_failed\":$nf,\"exit_code\":$rc,\"harness_wall_s\":$((t1-t0)),\"test_files_modified\":$mod,\"git_commits\":$commits,\"task\":\"$*\",\"self_report\":\"$self\"}" >> $ROOT/out/results.jsonl
echo >> $ROOT/out/results.jsonl
echo "== $S rc=$rc wall=$((t1-t0)) tasks_passed=$pt/$# commits=$commits"
