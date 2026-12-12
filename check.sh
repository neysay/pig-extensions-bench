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
for ev in evals/*/; do
  step "$ev run loads the eval and thaws its trees" "$PY" -m pigbench.run "${ev%/}" --arm - --task - --run 1 --check
  step "$ev drive plans a pass without running it" "$PY" -m pigbench.drive "${ev%/}" --dry-run --runs 1
done
if [ "$(uname -s)" = Darwin ]; then
  for ev in evals/*/; do
    # The profile the runner would write for one slot of this eval, and the
    # directories that slot uses: profile, run, sessions, agent, tree, network, scratch, pig_state, reads, log tag.
    P=$("$PY" -m pigbench.run "${ev%/}" --arm base --task check --run 0 --write-profile --paths)
    step "$ev the sandbox profile holds" "$PY" -m pigbench.sandboxcheck "$(echo "$P" | sed -n 1p)" \
      --run-dir "$(echo "$P" | sed -n 2p)" --sessions "$(echo "$P" | sed -n 3p)" \
      --agent "$(echo "$P" | sed -n 4p)" --tree "$(echo "$P" | sed -n 5p)" --network "$(echo "$P" | sed -n 6p)" --scratch "$(echo "$P" | sed -n 7p)" --pig-state "$(echo "$P" | sed -n 8p)" \
      --reads "$(echo "$P" | sed -n 9p)" --log-tag "$(echo "$P" | sed -n 10p)"
  done
fi
if [ $fail = 0 ]; then echo "check: the bench is sound"; else echo "check: FAILED"; exit 1; fi
