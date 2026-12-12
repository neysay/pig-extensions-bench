#!/usr/bin/env python3
"""Scorer for a choice of agent (Claude, 2026-12-11). Written for evals/routing.

The text scored is the parent's opening as session.decision_text writes it:

    turn=2 end=call; scout breadth=medium       the opening ended at a call the eval stops on
    turn=1 end=answer; (none)                   it answered and called nothing
    turn=3 end=window; bash; read; grep         it worked for itself through the whole window

The route of an opening:

    scout, researcher, explore   exactly one of the three is in the ending call
    a+b                          more than one of them in the same turn, names
                                 sorted: "researcher+scout"
    self                         it called tools and none of the three: its own
                                 reads, a shell, or a web tool of its own
    none                         it called no tool at all: it answered, or asked
    (empty)                      there was no opening to read; never right

"self" and "none" are kept apart because a parent that answers a question about
a file without opening it has not routed well, it has guessed.

A task's "expect" says what each route is worth, from 0 to 1: a map
{"researcher": 1, "explore": 0.5}, or a list, in which every route named is
worth 1. A route not named is worth 0.

Points are that worth times how soon the choice was made: the task's
"turn_weights" (the eval's task_defaults), one figure a turn, [1, 0.6, 0.3] if
none is given. Working for itself is not a choice that can be late, so "self"
and "none" are not weighted by turn.

"ok" is the best route for the task, at any turn. "points" is what the audit's
points lines read. "preset" is the breadth or depth the chosen agent was called
with: reported, never judged.
"""
import re

DELEGATES = ("scout", "researcher", "explore")
HEAD = re.compile(r"^turn=(\d+) end=(\w+)$")
TURN_WEIGHTS = (1.0, 0.6, 0.3)


def parse(text):
    """(turn, end, [(tool, {key: value})]) from a decision line. A line with no head is turn 1, end "call"."""
    parts = [p.strip() for p in (text or "").split(";")]
    turn, end = 1, "call"
    m = HEAD.match(parts[0]) if parts else None
    if m:
        turn, end, parts = int(m.group(1)), m.group(2), parts[1:]
    calls = []
    for part in parts:
        words = part.split()
        if not words or words[0] == "(none)":
            continue
        calls.append((words[0], dict(w.split("=", 1) for w in words[1:] if "=" in w)))
    return turn, end, calls


def route(text):
    if not (text or "").strip():
        return ""
    _, end, calls = parse(text)
    if not calls:
        return "none"
    picked = sorted({name for name, _ in calls if name in DELEGATES}) if end == "call" else []
    return "+".join(picked) if picked else "self"


def worth(task):
    expect = task["expect"]
    return dict(expect) if isinstance(expect, dict) else {name: 1 for name in expect}


def score(answer, task):
    got = route(answer)
    turn, _, calls = parse(answer)
    values = worth(task)
    value = values.get(got, 0) if got else 0
    weights = task.get("turn_weights") or TURN_WEIGHTS
    soon = 1 if got in ("self", "none") else (weights[turn - 1] if 0 < turn <= len(weights) else 0)
    best = [name for name, v in values.items() if v == max(values.values())]
    ok = got in best
    preset = ""
    for name, given in calls:
        if name == got:
            preset = given.get("breadth") or given.get("depth") or ""
            break
    return {"ok": ok, "route": got, "turn": turn, "worth": value, "points": round(value * soon, 3), "preset": preset,
            "tools": [name for name, _ in calls], "missing": [] if ok else best, "extra": [] if ok or not got else [got]}
