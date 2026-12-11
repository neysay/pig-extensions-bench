#!/bin/sh
# The bench's own check. Run it after any change here. Stdlib Python only.
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-/usr/bin/python3}
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else "python 3.9 or later is needed, this is " + sys.version)'
fail=0
step() { printf '== %s\n' "$1"; shift; if "$@"; then echo "   ok"; else echo "   FAIL"; fail=1; fi; }
step "python files compile" "$PY" -m compileall -q pigbench evals
for ev in evals/*/; do
  step "$ev eval.json and tasks load" "$PY" -c 'import sys; from pigbench import audit; e = audit.load_eval(sys.argv[1].rstrip("/")); assert e["task_list"] and e["arms"] and len(e["controls"]) == 2' "$ev"
  [ -f "$ev/fixtures.py" ] && step "$ev scorer fixtures" "$PY" "$ev/fixtures.py"
done
step "session parser and audit self-test" "$PY" -m pigbench.selftest
step "promote rules self-test" "$PY" -m pigbench.promotetest
step "run loads an eval and thaws its trees" "$PY" -m pigbench.run evals/codemode --arm base --task M1 --run 1 --check
step "drive plans a pass without running it" "$PY" -m pigbench.drive evals/codemode --dry-run --runs 1
if [ "$(uname -s)" = Darwin ]; then
  PROFILE=$("$PY" -m pigbench.run evals/codemode --arm base --task T1 --run 0 --write-profile)
  J=$("$PY" -m pigbench.paths codemode | awk '$1 == "journal" {print $2}')
  S=$("$PY" -m pigbench.paths codemode | awk '$1 == "scratch" {print $2}')
  step "the sandbox profile holds" "$PY" -m pigbench.sandboxcheck "$PROFILE" \
    --run-dir "${TMPDIR:-/tmp}/pigbench-runs/codemode/base-T1-0/repo" \
    --sessions "$J/sessions/base-T1-0" --agent "$S/agents/base" --tree "$S/trees/base"
fi
if [ $fail = 0 ]; then echo "check: the bench is sound"; else echo "check: FAILED"; exit 1; fi
