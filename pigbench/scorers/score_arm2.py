#!/usr/bin/env python3
"""Arm 2's scorer, with four changes proposed by Claude (reply 25).

score(answer, task) -> dict(hits, total, missing, extra, ordered, ok)
  trace       every expect present, function names in the order given; extra
              names allowed, because the path is a tree.
  mechanical  every expect present and no extra path, because the answer is a set.

Changes from /tmp/bench/score_arm2.py:
  1. The order test matches whole identifiers, as the presence test does. It
     used str.find, so "write" was found inside "writeFileAtomic".
  2. A function name counts only in code form: beside a backtick, before "(",
     or after "." . `add`, `write`, `execute` and `Prompt` are English words.
  3. A path matches by suffix at a path boundary, so an absolute path or a
     "./" path to an expected file is a hit and not an extra.
  4. The file the prompt itself names (task["files"] of a mechanical task) is
     not an extra.
  5. In a trace, a file matches by its base name as well ("report.go:683"
     after "explore/child.go:393"): the names are what a trace is judged on.
"""
import json, re, sys

PATH = re.compile(r"[A-Za-z0-9_.\-/]*[A-Za-z0-9_.\-]+\.go\b")

def name_spans(text, name):
    out = []
    for m in re.finditer(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(name), text):
        before = text[m.start() - 1] if m.start() else ""
        after = text[m.end()] if m.end() < len(text) else ""
        if before in "`." or after in "`(":
            out.append(m.start())
    return out

def path_is(seen, expect):
    return seen == expect or seen.endswith("/" + expect)

def paths_in(text):
    return {m.group(0) for m in PATH.finditer(text) if "/" in m.group(0)}

def score(answer, task):
    text = answer or ""
    seen = paths_in(text)
    names = [e for e in task["expect"] if "/" not in e]
    paths = [e for e in task["expect"] if "/" in e]
    missing = [e for e in names if not name_spans(text, e)]
    trace = task["kind"] == "trace"
    for e in paths:
        base = e.rsplit("/", 1)[-1]
        found = any(path_is(s, e) for s in seen)
        if not found and trace:
            found = re.search(r"(?<![A-Za-z0-9_.\-])%s\b" % re.escape(base), text) is not None
        if not found:
            missing.append(e)
    ordered = True
    if trace:
        pos = -1
        for e in names:
            later = [at for at in name_spans(text, e) if at > pos]
            if not later:
                ordered = False
                break
            pos = later[0]
    extra = []
    if task["kind"] == "mechanical":
        allowed = paths + list(task.get("files") or [])
        extra = sorted(s for s in seen if not any(path_is(s, e) for e in allowed))
    return {"hits": len(task["expect"]) - len(missing), "total": len(task["expect"]),
            "missing": missing, "extra": extra, "ordered": ordered,
            "ok": not missing and ordered and not extra}

if __name__ == "__main__":
    tasks = {t["id"]: t for t in json.load(open("/tmp/bench/tasks-codemode2.json"))}
    for line in open(sys.argv[1]):
        r = json.loads(line)
        if r.get("task") not in tasks:
            continue
        a = (r.get("details") or {}).get("answer") or ""
        print(r.get("task"), r.get("run"), score(a, tasks[r["task"]]))
