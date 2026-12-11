#!/usr/bin/env python3
"""Scorer v4 (Claude, 2026-12-09, after pass 2). score_v3 and score_arm2 are kept as they were.

Only the trace order test changes. Mechanical tasks are scored by score_v3.

The hole in v3: the order test took, for each expected name in turn, any
mention after the previous one. A long report mentions every function several
times, so a chain written in the wrong order passed (pass 2, cm-mixed T3 run 2:
execute -> Spawn -> realSpawn -> runForeground, when runForeground calls Spawn).

v4: where the report ends with an ANSWER line that names every expected
function in code form, the order is read from that line alone, by the first
mention of each name. Otherwise v3's test is used and the result says
"order_from": "report" so a reader knows it was the lenient test.

This leans towards failing. An ANSWER line that states the path backwards in
prose ("writeTree, reached from finishRun via readTree") fails though it is
right; pass 2 has one (cm-only T2 run 2). A wrong fail is read and corrected,
because every fail is read; a wrong pass is only found by reading everything.
The durable fix is a task that asks for the chain in a fixed form.
"""
import re
from . import score_arm2 as v2
from . import score_v3 as v3

ANSWER = re.compile(r"^ANSWER:\s*(.*?)(?=^NEEDS:|^VERDICT:|\Z)", re.S | re.M)


def score(answer, task):
    if task["kind"] != "trace":
        return v3.score(answer, task)
    out = v2.score(answer, task)
    out["order_from"] = "report"
    text = answer or ""
    m = None
    for m in ANSWER.finditer(text):
        pass
    line = m.group(1) if m else (text if len(text) < 1500 else "")
    names = [e for e in task["expect"] if "/" not in e]
    first = [min(v2.name_spans(line, n) or [-1]) for n in names]
    if line and all(p >= 0 for p in first):
        out["order_from"] = "answer"
        out["ordered"] = first == sorted(first)
        out["ok"] = not out["missing"] and out["ordered"] and not out["extra"]
    return out
