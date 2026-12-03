#!/usr/bin/env bash
# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Run the jobs of .github/workflows/ci.yml locally, without Docker.
#
# The ansible-core matrix and the fragment check are read from ci.yml, so
# this script follows the workflow. Sanity and units use `ansible-test --venv`
# instead of `--docker`. Python interpreters and per-version venvs are created
# with uv under .ci/ (ignored by git and by the collection build).
#
# Usage: scripts/ci-local.sh [job ...]
#   jobs: sanity units lint build generated integration changelog (default: all)
#   integration runs only when tests/integration/integration_config.yml exists
#   (scripts/testenv.sh up, then tests/integration/write-config.sh)
# Environment:
#   VERSIONS="2.16 2.22 devel"  limit the matrix (default: as in ci.yml)
#   SOURCE=head                 test the last commit instead of the working tree
#   BASE=<ref>                  base for the fragment check (default: main)
#   UV=<path>                   uv binary (default: uv on PATH, else bootstrapped into .ci/)
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
CI=$ROOT/.ci
JOBS=("$@")
[[ ${#JOBS[@]} -eq 0 ]] && JOBS=(sanity units lint build generated integration changelog)
SOURCE=${SOURCE:-worktree}
BASE=${BASE:-main}

export UV_PYTHON_INSTALL_DIR=$CI/pythons UV_CACHE_DIR=$CI/uv-cache
export XDG_CACHE_HOME=$CI/cache PIP_CACHE_DIR=$CI/cache/pip
export ANSIBLE_LOCAL_TEMP=$CI/tmp
mkdir -p "$CI/logs" "$CI/tmp"

log() { printf '\033[1m== %s\033[0m\n' "$*"; }
want() { local j; for j in "${JOBS[@]}"; do [[ $j == "$1" ]] && return 0; done; return 1; }

# --- uv ------------------------------------------------------------------
if [[ -z ${UV:-} ]]; then
  if command -v uv >/dev/null; then
    UV=$(command -v uv)
  else
    UV=$CI/bootstrap/bin/uv
    if [[ ! -x $UV ]]; then
      log "bootstrapping uv into .ci/bootstrap"
      python3 -m venv "$CI/bootstrap" || {
        echo "python3 -m venv failed; install uv (https://docs.astral.sh/uv/) or set UV=" >&2
        exit 2
      }
      "$CI/bootstrap/bin/pip" install -q uv
    fi
  fi
fi

# Controller Python per ansible-core version (each must be supported by it).
python_for() {
  case $1 in
    2.16 | 2.17) echo 3.12 ;;
    *) echo 3.13 ;;
  esac
}

pip_spec() {
  case $1 in
    devel) echo "https://github.com/ansible/ansible/archive/refs/heads/devel.tar.gz" ;;
    *) echo "ansible-core~=$1.0" ;;
  esac
}

# venv_for <version> [extra packages...] -> prints the venv's bin dir
venv_for() {
  local v=$1 py venv
  shift
  py=$(python_for "$v")
  venv=$CI/venv-$v
  if [[ ! -x $venv/bin/ansible-test ]] || [[ $v == devel && -z ${DEVEL_REUSED:-} ]]; then
    "$UV" python install -q "$py" >&2
    [[ -d $venv ]] || "$UV" venv -q -p "$py" "$venv" >&2
    "$UV" pip install -q -p "$venv/bin/python" --upgrade "$(pip_spec "$v")" shellcheck-py pyyaml >&2
    [[ $v == devel ]] && DEVEL_REUSED=1
  fi
  if [[ $# -gt 0 ]]; then
    "$UV" pip install -q -p "$venv/bin/python" "$@" >&2
  fi
  echo "$venv/bin"
}

# --- matrix from ci.yml --------------------------------------------------
TOOLS=$(venv_for 2.22)
read_matrix() {
  "$TOOLS/python" - "$ROOT/.github/workflows/ci.yml" "$1" <<'PY'
import sys, yaml
wf = yaml.safe_load(open(sys.argv[1]))
for v in wf["jobs"][sys.argv[2]]["strategy"]["matrix"]["ansible"]:
    print(v.replace("stable-", ""))
PY
}
filter_versions() {
  local v
  while read -r v; do
    if [[ -z ${VERSIONS:-} ]] || [[ " $VERSIONS " == *" $v "* ]]; then echo "$v"; fi
  done
}

# --- copy of the collection at ansible_collections/dateo/testudo ---------
WORK=$CI/work/ansible_collections/dateo/testudo
rm -rf "$CI/work"
mkdir -p "$WORK"
if [[ $SOURCE == head ]]; then
  git -C "$ROOT" archive HEAD | tar -x -C "$WORK"
  log "testing HEAD ($(git -C "$ROOT" rev-parse --short HEAD))"
else
  (cd "$ROOT" && git ls-files -z --cached --others --exclude-standard |
    while IFS= read -r -d '' f; do [[ -e $f ]] && printf '%s\0' "$f"; done |
    tar --null -T - -cf -) | tar -x -C "$WORK"
  log "testing working tree (tracked + untracked, not ignored)"
fi
# ansible-test needs a git repo to list the files under test.
git -C "$WORK" init -q && git -C "$WORK" add -A

RESULTS=()
FAIL=0
record() { # name rc [optional]
  local status=pass
  if [[ $2 != 0 ]]; then
    if [[ ${3:-} == optional ]]; then status="FAIL (allowed)"; else status=FAIL; FAIL=1; fi
  fi
  RESULTS+=("$(printf '%-28s %s' "$1" "$status")")
}

run_ansible_test() { # type version
  local t=$1 v=$2 bin rc=0
  bin=$(venv_for "$v")
  log "$t $v"
  (cd "$WORK" && PATH=$bin:$PATH ansible-test "$t" --venv --python "$(python_for "$v")" \
    --color no >"$CI/logs/$t-$v.log" 2>&1) || rc=$?
  [[ $rc != 0 ]] && tail -40 "$CI/logs/$t-$v.log"
  record "$t ($v)" "$rc" "$([[ $v == devel ]] && echo optional)"
}

if want sanity; then
  for v in $(read_matrix sanity | filter_versions); do run_ansible_test sanity "$v"; done
fi
if want units; then
  for v in $(read_matrix units | filter_versions); do run_ansible_test units "$v"; done
fi

if want lint; then
  log "ansible-lint"
  bin=$(venv_for 2.22 ansible-lint)
  rc=0
  (cd "$WORK" && PATH=$bin:$PATH ansible-lint >"$CI/logs/lint.log" 2>&1) || rc=$?
  tail -5 "$CI/logs/lint.log"
  record "ansible-lint" "$rc"
fi

if want build; then
  log "build"
  bin=$(venv_for 2.22)
  rc=0
  (
    cd "$WORK"
    version=$("$bin/python" -c 'import yaml; print(yaml.safe_load(open("galaxy.yml"))["version"])')
    rm -rf "$CI/out" "$CI/install"
    "$bin/ansible-galaxy" collection build --output-path "$CI/out"
    tar -tzf "$CI/out/dateo-testudo-$version.tar.gz" | sort >"$CI/logs/build-contents.txt"
    if grep -E '^\.(ansible|ci|git)/' "$CI/logs/build-contents.txt"; then
      echo "unwanted files in the tarball" >&2
      exit 1
    fi
    "$bin/ansible-galaxy" collection install "$CI/out/dateo-testudo-$version.tar.gz" -p "$CI/install" 2>/dev/null
    test -f "$CI/install/ansible_collections/dateo/testudo/MANIFEST.json"
  ) >"$CI/logs/build.log" 2>&1 || rc=$?
  [[ $rc != 0 ]] && tail -20 "$CI/logs/build.log"
  record "build" "$rc"
fi

if want generated && [[ -f $WORK/tools/generate.py ]]; then
  log "generated modules"
  bin=$(venv_for 2.22 pytest)
  rc=0
  (cd "$WORK" && "$bin/python" -m pytest -q -p no:cacheprovider tools/tests && "$bin/python" tools/generate.py --check) \
    >"$CI/logs/generated.log" 2>&1 || rc=$?
  tail -3 "$CI/logs/generated.log"
  record "generated modules" "$rc"
fi

if want integration; then
  config=$ROOT/tests/integration/integration_config.yml
  if [[ ! -f $config ]]; then
    RESULTS+=("$(printf '%-28s %s' "integration" "skipped (no tests/integration/integration_config.yml)")")
  else
    log "integration 2.22"
    cp "$config" "$WORK/tests/integration/integration_config.yml"
    bin=$(venv_for 2.22)
    rc=0
    (cd "$WORK" && PATH=$bin:$PATH ansible-test integration --venv --python "$(python_for 2.22)" --continue-on-error \
      --color no -v >"$CI/logs/integration.log" 2>&1) || rc=$?
    grep -E '^(PLAY RECAP|localhost|Running .* integration test role)' "$CI/logs/integration.log" || true
    [[ $rc != 0 ]] && tail -60 "$CI/logs/integration.log"
    record "integration (2.22)" "$rc"
  fi
fi

if want changelog; then
  log "changelog"
  bin=$(venv_for 2.22 antsibull-changelog)
  rc=0
  (cd "$WORK" && "$bin/antsibull-changelog" lint) >"$CI/logs/changelog.log" 2>&1 || rc=$?
  [[ $rc != 0 ]] && cat "$CI/logs/changelog.log"
  record "changelog lint" "$rc"

  # Fragment check: the step from ci.yml, against BASE..HEAD of the real repo.
  if git -C "$ROOT" rev-parse -q --verify "$BASE" >/dev/null &&
    [[ $(git -C "$ROOT" rev-parse HEAD) != $(git -C "$ROOT" rev-parse "$BASE") ]]; then
    step=$("$TOOLS/python" - "$ROOT/.github/workflows/ci.yml" <<'PY'
import sys, yaml
steps = yaml.safe_load(open(sys.argv[1]))["jobs"]["changelog"]["steps"]
print(next(s["run"] for s in steps if s.get("name", "").startswith("Require a fragment")))
PY
    )
    rc=0
    (cd "$ROOT" && BASE=$(git rev-parse "$BASE") bash -c "$step") >"$CI/logs/fragment.log" 2>&1 || rc=$?
    [[ $rc != 0 ]] && cat "$CI/logs/fragment.log"
    record "fragment check (vs $BASE)" "$rc"
    [[ $SOURCE != head ]] && echo "note: the fragment check looks at commits only, not the working tree"
  fi
fi

log "summary (logs in .ci/logs/)"
printf '%s\n' "${RESULTS[@]}"
exit $FAIL
