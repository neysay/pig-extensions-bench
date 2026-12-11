#!/usr/bin/env python3
"""Scorer v3 (Claude, 2026-12-09, after arm 3). score_arm2.py is kept frozen.

Only the mechanical branch changes; traces are scored by score_arm2 unchanged.
Three false fails found by reading all 75 arm 3 ANSWER lines:
  A. A file the answer names in order to rule it out ("background.go calls
     only one and is excluded", "next is runs.go with 35") was an extra.
  B. "agent.go/extension.go/panes.go/child.go" was read as one path.
  C. Bare names ("agent.go, child.go") did not match "subagent/agent.go".
Rules:
  - The text is split into clauses (sentence end, ";", dash, brackets). A path
    with a ruling-out cue on its own side of the clause (after it: "calls only
    one", "is excluded"; before it: "next is") is neither a hit nor an extra.
  - This is a judge of prose by cue words and it is not complete. Any answer it
    fails must still be read. The durable fix is a task that asks for the
    paths in a fixed form; see the arm 3 audit.
  - A slash-joined run of *.go names is split into its names.
  - A bare name matches an expect when exactly one expect has that base name;
    a bare name matching no expect is an extra unless ruled out.
  - task["files"] (the file the prompt names) is never an extra, as before.
Fixtures: score_v3_fixtures.py. Run it after any change here.
"""
import importlib.util, os, re
_s = importlib.util.spec_from_file_location("score_arm2", os.path.join(os.path.dirname(os.path.abspath(__file__)), "score_arm2.py"))
v2 = importlib.util.module_from_spec(_s); _s.loader.exec_module(v2)

TOKEN = re.compile(r"[A-Za-z0-9_.\-/]*[A-Za-z0-9_\-]+\.go\b")
# A ruling-out cue counts only on the side of the path where it is written:
# AFTER the path ("X calls only one", "X is excluded") or BEFORE it ("next is X").
AFTER = re.compile(r"\bcalls? only\b|\bonly (one|1|a single)\b|\b(is|are|was|were) (therefore |thus |so )?(excluded|out|not included|not counted)\b|\bdoes not qualify|\bdo not qualify|\bfalls? short|\bjust misses", re.I)
BEFORE = re.compile(r"\bnext (is|comes)\b|\brunner.up\b|\b(sixth|6th)\b", re.I)
SPLIT = re.compile(r"(?<=[a-z0-9`)])\.\s+|;|\s[—–-]\s|[()]")

def tokens(clause):
    out = []
    for m in TOKEN.finditer(clause):
        t = m.group(0)
        parts = t.split("/")
        if len(parts) > 1 and all(p.endswith(".go") for p in parts):
            out.extend(parts)          # rule B
        else:
            out.append(t)
    return [t for t in out if not t.startswith("_")]   # "_test.go" is a suffix, not a file

def score(answer, task):
    if task["kind"] != "mechanical":
        return v2.score(answer, task)
    text = answer or ""
    expect = list(task["expect"])
    allowed = expect + list(task.get("files") or [])
    bases = {}
    for e in allowed:
        bases.setdefault(e.rsplit("/", 1)[-1], []).append(e)
    def resolve(t):
        for e in allowed:
            if v2.path_is(t, e):
                return e
        if "/" not in t and len(bases.get(t, [])) == 1:
            return bases[t][0]         # rule C
        return None
    hit, extra, ruled = set(), set(), set()
    for clause in SPLIT.split(text):
        for m in TOKEN.finditer(clause):
            out = bool(AFTER.search(clause, m.end()) or BEFORE.search(clause[:m.start()]))
            for t in tokens(m.group(0)):
                e = resolve(t)
                if out:
                    ruled.add(e or t)      # rule A
                elif e:
                    hit.add(e)
                else:
                    extra.add(t)
    # a file listed plainly anywhere is a hit even if another clause hedges on it
    missing = [e for e in expect if e not in hit]
    extra = sorted(x for x in extra if x not in ruled)
    return {"hits": len(expect) - len(missing), "total": len(expect), "missing": missing,
            "extra": extra, "ordered": True, "ok": not missing and not extra,
            "ruled_out": sorted(ruled)}
