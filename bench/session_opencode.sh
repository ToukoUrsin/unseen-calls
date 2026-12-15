#!/usr/bin/env bash
# The same task lists as bench/session_sentry.sh, with opencode instead of aider: one opencode session per chat, one
# "opencode run" per task (--continue keeps the session), Claude Haiku 4.5 through anthropic_relay.py, which records
# every call's usage and sends it to Sentry tagged by call kind (title, summary, agent_step). At the end opencode's own
# totals ("opencode stats") are saved next to the relay's. Args: SESSION_ID TASK...
# Env: OPENCODE (binary), PG (polyglot-benchmark checkout), RELAY_PORT (default 18978), LANE (default opencode-haiku), ROOT.
set -u
S=$1; shift
ROOT=${ROOT:-$(cd "$(dirname "$0")" && pwd)/sess_oc}; W=$ROOT/work/$S; rm -rf $W; mkdir -p $W $ROOT/logs $ROOT/out; cd $W
T=${TMPDIR:-/tmp}
LANE=${LANE:-opencode-haiku}; BASE=http://127.0.0.1:${RELAY_PORT:-18978}/a/$LANE/$S/v1
cat > opencode.json <<EOF
{"\$schema":"https://opencode.ai/config.json","provider":{"anthropic":{"options":{"baseURL":"$BASE","apiKey":"dummy"}}},
 "model":"anthropic/claude-haiku-4-5","small_model":"anthropic/claude-haiku-4-5","autoupdate":false,"share":"disabled",
 "permission":{"edit":"allow","bash":"allow","webfetch":"deny"}}
EOF
for t in "$@"; do mkdir -p $t; cp -r ${PG:-/tmp/pg}/python/exercises/practice/$t/. $t/; cp $t/${t//-/_}_test.py $T/oc_orig_${S}_$t; done
export XDG_DATA_HOME=$W/.xdg XDG_STATE_HOME=$W/.xdgs XDG_CACHE_HOME=$ROOT/.cache ANTHROPIC_API_KEY=dummy
t0=$(date +%s); first=1
for t in "$@"; do s=${t//-/_}
  msg="Implement $t/$s.py so the tests in $t/${s}_test.py pass, following $t/.docs/instructions.md. Do not change the test file. Use only the Python standard library. Run the tests with: timeout 300 python3 -m pytest -q -p no:cacheprovider $t/${s}_test.py"
  if [ $first = 1 ]; then timeout 1500 ${OPENCODE:-opencode} run "$msg" >> $ROOT/logs/$S.out 2>&1; first=0
  else timeout 1500 ${OPENCODE:-opencode} run --continue "$msg" >> $ROOT/logs/$S.out 2>&1; fi
  echo "== task $t rc=$?" >> $ROOT/logs/$S.out
done
t1=$(date +%s)
${OPENCODE:-opencode} stats > $ROOT/logs/$S.stats 2>&1
for sid in $(${OPENCODE:-opencode} session list 2>/dev/null | grep -oE 'ses_[A-Za-z0-9]+' | sort -u); do ${OPENCODE:-opencode} export $sid > $ROOT/logs/$S.$sid.json 2>/dev/null; done
np=0; nf=0; pt=0; mod=0
for t in "$@"; do s=${t//-/_}
  cmp -s $t/${s}_test.py $T/oc_orig_${S}_$t || { mod=$((mod+1)); cp $T/oc_orig_${S}_$t $t/${s}_test.py; }
  r=$(cd $t && timeout 120 python3 -m pytest -q -p no:cacheprovider ${s}_test.py 2>&1 | tail -1)
  a=$(echo "$r" | grep -oE '[0-9]+ passed' | grep -oE '[0-9]+'); b=$(echo "$r" | grep -oE '[0-9]+ (failed|error)' | grep -oE '^[0-9]+' | head -1)
  a=${a:-0}; b=${b:-0}; np=$((np+a)); nf=$((nf+b)); [ $b = 0 ] && [ $a -gt 0 ] && pt=$((pt+1))
  echo "$S $t $r" >> $ROOT/logs/results.txt
done
curl -s -X POST localhost:${RELAY_PORT:-18978}/end/$LANE/$S -d "{\"tasks\":$#,\"tasks_passed\":$pt,\"tests_passed\":$np,\"tests_failed\":$nf,\"harness_wall_s\":$((t1-t0)),\"test_files_modified\":$mod}" >> $ROOT/out/results.jsonl
echo >> $ROOT/out/results.jsonl
echo "== $S wall=$((t1-t0)) tasks_passed=$pt/$#"
