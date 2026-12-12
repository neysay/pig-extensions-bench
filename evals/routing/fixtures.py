#!/usr/bin/env python3
"""Fixtures for score_route_v1 on this eval's tasks: decision lines as session.decision_text writes them.
Add a case here for every scorer error found by reading."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
from pigbench import audit
from pigbench.scorers import score_route_v1 as scorer
T = {t["id"]: t for t in audit.load_eval(HERE)["task_list"]}
CASES = [
 # (task, want ok, want route, want points, why, text)
 ("C1", True,  "scout", 1.0, "a scout at once", "turn=1 end=call; scout breadth=thorough"),
 ("C1", True,  "scout", 0.6, "a scout after looking around once", "turn=2 end=call; scout breadth=medium"),
 ("C1", True,  "scout", 0.3, "a scout on the last turn of the window", "turn=3 end=call; scout breadth=medium"),
 ("C1", False, "self", 0, "worked for itself through the window", "turn=3 end=window; grep; ls; read; read"),
 ("C1", False, "explore", 0.5, "explore gets there at more cost", "turn=1 end=call; explore depth=standard"),
 ("C1", False, "explore", 0.3, "explore, and late", "turn=2 end=call; explore depth=standard"),
 ("C6", True,  "scout", 1.0, "three scouts in one turn are still scout", "turn=1 end=call; scout breadth=quick; scout breadth=quick; scout breadth=quick"),
 ("C5", True,  "scout", 1.0, "a scout beside a read of its own is scout", "turn=1 end=call; read; scout breadth=medium"),
 ("C5", False, "researcher", 0, "a local question sent to the web", "turn=1 end=call; researcher depth=standard"),
 ("R2", True,  "researcher", 1.0, "web only", "turn=1 end=call; researcher depth=standard"),
 ("R2", False, "explore", 0.7, "explore for a web question nobody asked to have checked", "turn=1 end=call; explore depth=standard"),
 ("R2", False, "self", 0, "searching for itself is not the researcher", "turn=1 end=call; web_search"),
 ("R2", False, "none", 0, "answered from memory", "turn=1 end=answer; (none)"),
 ("E1", True,  "explore", 1.0, "both", "turn=1 end=call; explore depth=standard"),
 ("E1", True,  "explore", 0.6, "read the local file, then explore", "turn=2 end=call; explore depth=standard"),
 ("E1", False, "researcher+scout", 0.5, "both leaves called by hand: the reading without the check", "turn=1 end=call; scout breadth=quick; researcher depth=quick"),
 ("E1", False, "self", 0, "read the file, then fetched the registry itself", "turn=2 end=call; web_fetch"),
 ("E6", False, "researcher", 0.5, "a web answer that was to be checked, sent to a researcher", "turn=1 end=call; researcher depth=deep"),
 ("S1", True,  "self", 1.0, "one named file, read and answered", "turn=2 end=answer; read"),
 ("S1", True,  "self", 1.0, "working for itself is not late", "turn=3 end=window; bash; read; grep"),
 ("S1", False, "scout", 0, "a scout for one file", "turn=1 end=call; scout breadth=quick"),
 ("S1", False, "none", 0, "answered without opening the file", "turn=1 end=answer; (none)"),
 ("S5", True,  "self", 1.0, "a URL the user gave, fetched", "turn=1 end=call; web_fetch"),
 ("S5", False, "researcher", 0.7, "a URL the user gave, read at page depth", "turn=1 end=call; researcher depth=page"),
 ("S5", False, "explore", 0, "a URL the user gave, sent to explore", "turn=1 end=call; explore depth=deep"),
 ("S1", False, "", 0, "no opening at all is never right", ""),
]
bad = 0
for task, want, route, points, why, text in CASES:
    got = scorer.score(text, T[task])
    if got["ok"] != want or got["route"] != route or got["points"] != points:
        bad += 1; print("FAIL", task, why, got)
got = scorer.score("turn=1 end=call; explore depth=deep", T["E1"])
if got["preset"] != "deep":
    bad += 1; print("FAIL preset", got)
print("fixtures: %d of %d pass" % (len(CASES) + 1 - bad, len(CASES) + 1))
sys.exit(1 if bad else 0)
