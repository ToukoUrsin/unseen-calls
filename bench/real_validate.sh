#!/usr/bin/env bash
# validate candidate tasks: commit's tests must fail on the parent and pass on the commit
cd "$(dirname "$0")"; H=$PWD
uv venv -q /tmp/v -p 3.12 && uv pip install -q -p /tmp/v pytest || exit 3
git clone -q https://github.com/andialbrecht/sqlparse /tmp/sp || exit 4
cd /tmp/sp; git rev-parse HEAD > $H/pin.txt
: > $H/val.tsv
while read h; do [ -z "$h" ] && continue
  tf=$(git show --format= --name-only $h -- tests | tr '\n' ' '); py=$(git show --format= --name-only $h -- 'tests/*.py' | tr '\n' ' ')
  git checkout -qf $h^; git clean -qfdx
  base=$(timeout 300 /tmp/v/bin/python -m pytest -q -p no:cacheprovider tests 2>&1 | tail -1)
  git checkout -q $h -- $tf
  par=$(timeout 300 /tmp/v/bin/python -m pytest -q -p no:cacheprovider $py 2>&1 | tail -1)
  git checkout -qf $h; git clean -qfdx
  fix=$(timeout 300 /tmp/v/bin/python -m pytest -q -p no:cacheprovider $py 2>&1 | tail -1)
  printf '%s\t%s\t%s\t%s\n' "$h" "$base" "$par" "$fix" >> $H/val.tsv
done < $H/cands.txt
cat $H/val.tsv
