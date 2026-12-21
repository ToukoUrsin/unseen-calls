#!/usr/bin/env bash
# Since when does aider throw its summaries away? Installs aider releases side by side (needs uv) and runs the same
# six-request chat on each, against the stand-in model in fake_model.py. No API key, no cost, about two minutes.
#   bench/version_check/run.sh [VERSION...] | tee runs/version-check.txt        "main" installs aider's main branch
set -eu
HERE=$(cd "$(dirname "$0")" && pwd); D=${WORK:-$(mktemp -d)}; PORT=${PORT:-48321}; mkdir -p "$D"; cd "$D"
python3 "$HERE/fake_model.py" $PORT & trap "kill $!" EXIT
for v in ${@:-0.71.1 0.72.0 0.86.2 main}; do
  [ $v = main ] && spec="aider-chat @ git+https://github.com/Aider-AI/aider" || spec="aider-chat==$v"
  [ -d venv-$v ] || uv venv -q --python 3.12 venv-$v
  uv pip install -q --python venv-$v/bin/python "$spec" $( [[ $v = 0.7[12].* ]] && echo configargparse==1.7 )   # these two pin a version that was later yanked from PyPI
  rm -rf chat-$v; mkdir chat-$v; cd chat-$v; git init -q; git config index.version 2; git config user.email a@example.invalid; git config user.name t; echo x > README; git add README; git commit -q -m start
  printf 'write part %s\n' one two three four five six > turns.txt; echo /exit >> turns.txt
  OPENAI_API_KEY=x OPENAI_API_BASE=http://127.0.0.1:$PORT/v1 ../venv-$v/bin/python "$HERE/probe.py" --model openai/stand-in --edit-format diff --yes-always \
    --no-check-update --analytics-disable --no-show-model-warnings --no-pretty --no-fancy-input < turns.txt > ../chat-$v.log 2>&1 || true
  cd ..; grep PROBE chat-$v.log || { echo "aider $v: no result"; tail -5 chat-$v.log; }
done
