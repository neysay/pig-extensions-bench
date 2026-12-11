#!/usr/bin/env python3
"""Fixtures for score_v3 on this eval's tasks. Real ANSWER lines from arm 3, made-up wrong answers,
and the trace cases that went wrong in arm 2. Add a case here for every scorer error found by reading."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
from pigbench.scorers import score_v4 as score_v3   # v4 scores mechanical tasks with v3 and adds the strict trace order test
A = json.load(open(os.path.join(HERE, "fixture_answers.json")))
T = {t["id"]: t for t in json.load(open(os.path.join(HERE, "tasks.json")))}
M1 = "subagent/rexpanes.go (57), ask/nav.go (46), subagent/guard.go (43), web/mediatools.go (42), subagent/background.go (36)"
M3 = "subagent/agent.go, subagent/child.go, subagent/extension.go, subagent/panes.go, subagent/pool.go, subagent/rexpanes.go"
CASES = [
 # (task, want ok, why, text)
 ("M1", True,  "A: runner-up named in prose (base2 M1 2)", M1 + " — the five non-test Go files in the repo with the most declared functions and methods, most first; next is subagent/runs.go with 35."),
 ("M2", True,  "B: slash-joined bare names (cm-mixed M2 2)", "`subagent/agent.go`, `subagent/child.go`, `subagent/extension.go`, `subagent/panes.go`, `subagent/prompt.go` (calls: `isChildSession` in agent.go/extension.go/panes.go/child.go, `guardRefusal`, `guardKeyFor`, `guardNumber` in child.go, `shortClock` in prompt.go). If guard.go counts as a caller of its own helpers, add `subagent/guard.go`."),
 ("M3", True,  "A: near miss ruled out (base2 M3 1)", "`subagent/agent.go`, `subagent/child.go`, `subagent/extension.go`, `subagent/panes.go`, `subagent/pool.go`, `subagent/rexpanes.go` — each calls at least two package-level functions defined in `subagent/runs.go` (agent.go: runFrom, beginRun; child.go: attachSession, openStream). `subagent/background.go` calls only one (`observe`) and is therefore excluded."),
 ("M3", True,  "C: bare names (base M3 3)", "agent.go, child.go, extension.go, panes.go, pool.go, rexpanes.go (and, literally, runs.go itself, which calls its own package-level helpers)."),
 ("M3", True,  "A: near miss after a semicolon (base M3 5)", "`subagent/agent.go`, `subagent/child.go`, `subagent/extension.go`, `subagent/panes.go`, `subagent/pool.go`, `subagent/rexpanes.go` — and, read literally, `subagent/runs.go` itself, which calls seven of its own package-level functions (`newRunID`, `makeRunDir`); `subagent/background.go` calls only one (`observe`) and so does not qualify."),
 ("M3", True,  "plain list", M3),
 ("M1", True,  "'_test.go' is a suffix, not a file (cm-on M1 2)", M1 + " — top-level `func` declarations (functions plus methods) per file, `_test.go` excluded."),
 ("M2", True,  "'Excluding' before the members (base M2 1)", "Excluding the defining file, the non-test files in subagent/ that call at least one package-level function from subagent/guard.go are subagent/agent.go (isChildSession, line 101), subagent/child.go (isChildSession 128), subagent/extension.go (isChildSession, line 54), subagent/panes.go (isChildSession, line 98) and subagent/prompt.go (shortClock, line 64); if the defining file counts, add subagent/guard.go itself."),
 ("M2", True,  "'outside guard.go itself' (cm-on M2 4)", "Every non-test file in `subagent/` outside guard.go itself that calls a package-level function defined in `subagent/guard.go` is `subagent/child.go` (`isChildSession`), `subagent/extension.go` and `subagent/agent.go` and `subagent/panes.go` (`isChildSession`), and `subagent/prompt.go` (`shortClock`)."),
 ("M3", True,  "'calls only `observe`' (base M3 2)", M3 + " — each calls at least two package-level functions from subagent/runs.go (background.go calls only `observe`, and subagent/cmd/coresum is a separate `package main`)."),
 ("M3", True,  "absolute paths", ", ".join("/private/tmp/bench/work/x/" + p for p in T["M3"]["expect"])),
 ("M3", False, "wrong file listed as a member", M3 + ", subagent/background.go"),
 ("M3", False, "wrong file as a bare name", "agent.go, child.go, extension.go, panes.go, pool.go, rexpanes.go, background.go"),
 ("M3", False, "one expected file missing", "subagent/agent.go, subagent/child.go, subagent/extension.go, subagent/panes.go, subagent/pool.go"),
 ("M3", False, "expected file only ruled out", "subagent/agent.go, subagent/child.go, subagent/extension.go, subagent/panes.go, subagent/pool.go; subagent/rexpanes.go calls only one and is excluded"),
 ("M1", False, "arm 2 failure: truncated top five", "ask/nav.go (46), ask/extension.go (30), explore/child.go (28), ask/render.go (25), ask/state.go (22)"),
 ("M1", False, "sixth file listed as a sixth member", M1 + ", subagent/runs.go (34)"),
 ("T1", True,  "trace: path with a sibling call named, base name for the second file", '`reportExecute` (explore/child.go:393) calls `r.add(...)` for each finding and then `r.write()` (explore/report.go:498), which renders `r.markdown()` and hands the bytes to `writeFileAtomic(path, []byte(doc))` (report.go:535).'),
 ("T1", False, "trace: a step missing", "`reportExecute` in explore/child.go calls `writeFileAtomic` in explore/report.go."),
 ("T1", False, "trace: steps out of order", "`writeFileAtomic` (explore/report.go) is reached from `write()`, which `reportExecute` (explore/child.go) calls."),
 ("T1", False, "trace: `write` only as an English word", "`reportExecute` in explore/child.go will write through `writeFileAtomic` in explore/report.go."),
 ("T3", False, "trace: right functions, wrong order, names repeated later (pass 2 cm-mixed T3 2, v3 passed it)", A["cm-mixed T3 2"]),
 ("T3", True,  "trace: the same chain in the right order (pass 2 cm-mixed T3 1)", A["cm-mixed T3 1"]),
 ("T2", False, "KNOWN WRONG FAIL, pinned: a right path stated backwards in prose (pass 2 cm-only T2 2). Read every fail.", A["cm-only T2 2"]),
 ("M2", False, "wrong member in prose without a cue", "subagent/agent.go, subagent/child.go, subagent/extension.go, subagent/panes.go, subagent/prompt.go and subagent/pool.go call them."),
]
bad = 0
for task, want, why, text in CASES:
    got = score_v3.score(text, T[task])
    if got["ok"] != want:
        bad += 1; print("FAIL", task, why, got)
print("fixtures: %d of %d pass" % (len(CASES) - bad, len(CASES)))
sys.exit(1 if bad else 0)
