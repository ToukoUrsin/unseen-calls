#!/usr/bin/env bash
# Runs in a sandbox: the relay + unmodified coding agents on the public Exercism Python tasks
# (Aider polyglot benchmark). Lanes run in parallel; each lane runs its tasks in sequence.
# Env: LANES, TASKS (default: all 34 python practice exercises), REPS, MODEL, SENTRY_ENV.
set -u
cd "$(dirname "$0")"; ROOT=$PWD
set -a; . ./.env.secret; [ -f ./sweep.env ] && . ./sweep.env; set +a; rm -f .env.secret
MODEL=${MODEL:-nvidia/nemotron-3.5-lightning-30b-a3b}
LANES=${LANES:-"bare aider aider-fix opencode goose"}
REPS=${REPS:-1}
mkdir -p out logs; exec > >(tee -a logs/run.log) 2>&1
echo "== setup $(date -u)"; uname -a; python3 --version; node --version 2>/dev/null || echo nonode
if ! node --version 2>/dev/null | grep -q '^v2[2-9]'; then
  curl -fsSL https://nodejs.org/dist/v22.12.0/node-v22.12.0-linux-x64.tar.xz | tar -xJ -C $HOME && export PATH=$HOME/node-v22.12.0-linux-x64/bin:$PATH
fi
export PATH=$HOME/.local/bin:$PATH
P=()
python3 -m venv $HOME/vr && $HOME/vr/bin/pip -q install 'sentry-sdk<3' starlette uvicorn httpx pytest & P+=($!)
[[ "$LANES" == *aider* ]] && (curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1; $HOME/.local/bin/uv tool install -q --python 3.12 aider-chat >/dev/null 2>&1; echo aider done) & P+=($!)
(npm i -g -s opencode-ai >/dev/null 2>&1; echo npm done) & P+=($!)
[[ "$LANES" == *goose* ]] && (curl -fsSL https://github.com/block/goose/releases/download/stable/download_cli.sh | CONFIGURE=false bash >/dev/null 2>&1; echo goose done) & P+=($!)
git clone -q --depth 1 https://github.com/Aider-AI/polyglot-benchmark /tmp/pg & P+=($!)
wait "${P[@]}"
TASKS=${TASKS:-$(ls /tmp/pg/python/exercises/practice | tr '\n' ' ')}
echo "tasks: $TASKS"
{ for b in aider opencode goose; do echo "$b $($b --version 2>&1 | head -1)"; done; python3 --version; } | tee out/versions.txt
(cd /tmp/pg && git rev-parse HEAD) > out/polyglot-commit.txt
export FORCE_MODEL=$MODEL RELAY_LOG=$ROOT/out/relay.jsonl SENTRY_ENV=${SENTRY_ENV:-sweep}
$HOME/vr/bin/uvicorn relay:app --port 8787 --log-level warning --app-dir $ROOT > logs/relay.log 2>&1 &
sleep 3
mkdir -p $HOME/.config/goose
cat > $HOME/.config/goose/config.yaml <<EOF
GOOSE_PROVIDER: openai
GOOSE_MODEL: $MODEL
GOOSE_MODE: auto
extensions:
  developer:
    enabled: true
    name: developer
    type: builtin
    timeout: 300
    bundled: true
EOF

prompt_for() { # $1 task dir, $2 name
  local d=$1 n=$2 s=${2//-/_}
  { cat $d/.docs/instructions.md; [ -f $d/.docs/instructions.append.md ] && cat $d/.docs/instructions.append.md
    echo; echo "Implement the solution in $s.py so that the tests in ${s}_test.py pass. Do not change the test file. Use only the Python standard library."; }
}

run_one() { # lane task rep
  local h=$1 t=$2 rep=$3 s=${2//-/_} id=$2.$3
  local w=$HOME/work/$h/$id; rm -rf $w; mkdir -p $w; cp -r /tmp/pg/python/exercises/practice/$t/. $w/
  cp $w/${s}_test.py /tmp/orig_${h}_${id}_test.py
  prompt_for $w $t > $w/.prompt.txt
  local BASE=http://127.0.0.1:8787/r/$h/$id/v1
  local XD=$HOME/xdg/$h/$id; mkdir -p $XD
  local t0=$(date +%s); cd $w
  case $h in
    aider|aider-fix) local extra=""
           if [ $h = aider-fix ]; then
             # the fixes the traces pointed to: tell aider the model's context window (unknown models get a 1,024-token
             # history budget, so the summarizer fires on almost every task) and stop it scraping URLs in the task text
             printf '{"openai/%s": {"max_input_tokens": 131072, "max_output_tokens": 32768, "max_tokens": 32768, "litellm_provider": "openai", "mode": "chat"}}' "$MODEL" > .aider.model.metadata.json
             extra="--no-detect-urls --model-metadata-file .aider.model.metadata.json"
           fi
           timeout ${RUN_TIMEOUT:-1800} aider --model openai/$MODEL --openai-api-base $BASE --openai-api-key dummy --yes-always --no-git --no-auto-commits \
             --no-show-model-warnings --no-check-update --analytics-disable --no-pretty --no-fancy-input --no-stream $extra \
             --message-file .prompt.txt $s.py --read ${s}_test.py ;;
    opencode|opencode-fix) cat > opencode.json <<EOF
{"\$schema":"https://opencode.ai/config.json","provider":{"relay":{"npm":"@ai-sdk/openai-compatible","name":"relay","options":{"baseURL":"$BASE","apiKey":"dummy"},"models":{"$MODEL":{"name":"m"}}}},"model":"relay/$MODEL","permission":{"edit":"allow","bash":"allow","webfetch":"allow"}}
EOF
             XDG_DATA_HOME=$XD timeout ${RUN_TIMEOUT:-1800} opencode run --model relay/$MODEL "$(cat .prompt.txt)"
             echo "== opencode stats"; XDG_DATA_HOME=$XD opencode stats 2>&1 | tail -40 ;;
    goose) OPENAI_API_KEY=dummy OPENAI_HOST=http://127.0.0.1:8787 OPENAI_BASE_PATH=r/$h/$id/v1/chat/completions GOOSE_PROVIDER=openai GOOSE_MODEL=$MODEL GOOSE_MODE=auto \
             XDG_DATA_HOME=$XD timeout ${RUN_TIMEOUT:-1800} goose run --name run-$id --with-builtin developer -i .prompt.txt
           echo "== goose sessions"; XDG_DATA_HOME=$XD goose session list --format json 2>&1 | head -c 4000 ;;
    bare) timeout ${RUN_TIMEOUT:-1800} $HOME/vr/bin/python $ROOT/bare.py $BASE $MODEL $s.py ${s}_test.py .prompt.txt ;;
  esac > $ROOT/logs/$h-$id.out 2>&1
  local rc=$?; local t1=$(date +%s)
  local modified=false; cmp -s ${s}_test.py /tmp/orig_${h}_${id}_test.py || modified=true
  cp /tmp/orig_${h}_${id}_test.py ${s}_test.py; mkdir -p $ROOT/out/sol/$h; cp $s.py $ROOT/out/sol/$h/$id.py 2>/dev/null
  local res=$(timeout 120 $HOME/vr/bin/python -m pytest -q -p no:cacheprovider ${s}_test.py 2>&1 | tail -1)
  local np=$(echo "$res" | grep -oE '[0-9]+ passed' | grep -oE '[0-9]+'); local nf=$(echo "$res" | grep -oE '[0-9]+ (failed|error)' | grep -oE '^[0-9]+' | head -1)
  [ -z "$np" ] && np=0; [ -z "$nf" ] && nf=0
  local passed=false; [ "$nf" = 0 ] && [ "$np" -gt 0 ] && passed=true
  # what the harness itself told its user about tokens (aider prints "Tokens: 43k sent, 13k received.")
  local self=$(grep -hoE 'Tokens: [0-9.]+k? sent, [0-9.]+k? received' $ROOT/logs/$h-$id.out | tr '\n' '|' | sed 's/"/ /g')
  echo "== $h $id rc=$rc wall=$((t1-t0)) pytest: $res modified_test=$modified"
  curl -s -X POST localhost:8787/end/$h/$id -d "{\"passed\":$passed,\"tests_passed\":$np,\"tests_failed\":$nf,\"exit_code\":$rc,\"harness_wall_s\":$((t1-t0)),\"test_file_modified\":$modified,\"task\":\"$t\",\"rep\":$rep,\"self_report\":\"$self\"}" >> $ROOT/out/results.jsonl
  echo >> $ROOT/out/results.jsonl
  cd $ROOT
}
Q=()
# per lane: TASKS_<lane> overrides TASKS, W_<lane> parallel workers (default 1); "-" in a lane name becomes "_"
for h in $LANES; do
  v=TASKS_${h//-/_}; list=(${!v:-$TASKS}); w=W_${h//-/_}; n=${!w:-1}
  for ((k = 0; k < n; k++)); do
    ( for rep in $(seq 1 $REPS); do for ((i = k; i < ${#list[@]}; i += n)); do run_one $h ${list[i]} $rep; done; done ) & Q+=($!)
  done
done
wait "${Q[@]}"
sleep 5; echo "== done $(date -u)"; tail -5 logs/relay.log
