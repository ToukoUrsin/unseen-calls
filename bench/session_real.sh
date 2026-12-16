#!/usr/bin/env bash
# One aider chat on a real repository (sqlparse), several real tasks from its history asked one after another, traced
# in process by sentry_aider.py. Args: CHAT (c1..c6, rows of real_tasks.tsv). Env: SENTRY_DSN, SENTRY_ENV, LANE,
# COUNT (--keep-summaries for the fixed arm), SP (sqlparse clone, default /tmp/sp), NTASKS (first N tasks only),
# ROOT, MODEL, PY (python with aider 0.86.2 + sentry-sdk; its bin/ on PATH gives /test a python with pytest).
#
# Each task: the repo is at the parent of the real commit (so the commit's test changes are not there), the source
# files the commit changed are /add-ed (as a user who knows where the bug lives would), and the request is the commit
# subject and the linked issue title in plain words. The user then runs the repo's existing tests with /test (aider
# sees the output only if they fail), /drop-s the files, and moves to the next task's parent with /git (output not
# shown to the model; the chat history carries on, as when a user switches branches mid-chat). After the chat each
# task is graded: aider's final tree for that task (tag done-N) plus the real commit's test files, pass = no test of
# those files fails.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
S=$1; ROOT=${ROOT:-$HERE/sess_real}; W=$ROOT/work/$S; rm -rf $W; mkdir -p $ROOT/logs $ROOT/out $ROOT/work
mapfile -t ROWS < <(awk -F'\t' -v c=$S '$1==c' $HERE/real_tasks.tsv | head -n ${NTASKS:-99})
git clone -q ${SP:-/tmp/sp} $W && cd $W || exit 2
git config user.email bench@example.invalid; git config user.name bench; git config commit.gpgsign false; git config core.hooksPath /dev/null
: > ../turns-$S.txt; i=0
for r in "${ROWS[@]}"; do IFS=$'\t' read -r _ h src tf ask <<< "$r"; i=$((i+1))
  if [ $i = 1 ]; then git checkout -qf $h^ || exit 3; else echo "/git checkout -qf $h^" >> ../turns-$S.txt; fi
  { echo "/add $src"; echo "$ask"
    echo "/test timeout 300 python -m pytest -q -x -p no:cacheprovider tests"
    echo "/drop"; echo "/git add -A sqlparse tests"; echo "/git commit -qm 'task $i done' --allow-empty"; echo "/git tag done-$i"; } >> ../turns-$S.txt
done
LANE=${LANE:-real}
t0=$(date +%s)
SENTRY_SESSION_NAME="aider chat $S (sqlparse)" SENTRY_CONVERSATION_ID="$LANE:$S" timeout 5400 ${PY:-python3} $HERE/../sentry_aider.py ${COUNT:-} --model ${MODEL:-anthropic/claude-haiku-4-5-20251001} \
  --yes-always --no-check-update --analytics-disable --no-pretty --no-fancy-input --no-show-model-warnings < ../turns-$S.txt > $ROOT/logs/$S.out 2>&1
rc=$?; t1=$(date +%s)
pt=0; i=0; per=""
for r in "${ROWS[@]}"; do IFS=$'\t' read -r _ h src tf ask <<< "$r"; i=$((i+1))
  ok=0
  if git rev-parse -q --verify done-$i >/dev/null; then
    git checkout -qf done-$i; git clean -qfd -e '.aider*'; git checkout -q $h -- $tf
    py=$(for f in $tf; do case $f in *.py) echo $f;; esac; done)
    res=$(timeout 300 ${PY:-python3} -m pytest -q -p no:cacheprovider $py 2>&1 | tail -1)
    echo "$res" | grep -qE '[0-9]+ passed' && ! echo "$res" | grep -qE '[0-9]+ (failed|errors?)\b' && ok=1
    changed=$(git diff --stat $h^ done-$i -- sqlparse | tail -1)
  else res="no done-$i tag (chat ended early)"; changed=""; fi
  pt=$((pt+ok)); per="$per{\"task\":$i,\"commit\":\"$h\",\"passed\":$ok},"
  echo "$S $i $h ok=$ok | $res | aider changed: $changed" >> $ROOT/logs/results.txt
done
echo "{\"session\":\"$S\",\"tasks\":$i,\"tasks_passed\":$pt,\"exit_code\":$rc,\"harness_wall_s\":$((t1-t0)),\"git_commits_by_aider\":$(git log --all --author=bench --format=%s | grep -vc '^task [0-9]* done$'),\"per_task\":[${per%,}]}" >> $ROOT/out/results.jsonl
echo "== $S rc=$rc wall=$((t1-t0)) tasks_passed=$pt/$i"
