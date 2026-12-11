"""Self-test of promote.py's rules on made-up rows. Run by check.sh."""
import collections, sys

from pigbench import promote


def row(arm, task, run, ok=True, tokens=100, outside=(), breach=()):
    return {"arm": arm, "task": task, "run": run, "ok": ok, "tokens": tokens, "turns": 5, "seconds": 1.0,
            "outside": list(outside), "arm_breach": list(breach), "row_turns": 5, "row_tokens": tokens}


def main():
    bad = []

    def want(name, got, expect):
        if got != expect:
            bad.append("%s: got %r, want %r" % (name, got, expect))

    one = {k: {"x": 4} for k in promote.SAME}
    want("one comparison", promote.one_comparison(one), [])
    two = dict(one, tree={"a": 2, "b": 2})
    want("two trees refused", len(promote.one_comparison(two)), 1)
    want("two trees allowed when tree is not asked", promote.one_comparison(two, [k for k in promote.SAME if k != "tree"]), [])

    arms, tasks = ["base", "cand"], ["T1", "M1"]
    good = [row(a, t, n) for a in arms for t in tasks for n in (1, 2, 3)]
    want("complete", promote.complete(good, arms, tasks, 3), [])
    want("too few runs", len(promote.complete(good, arms, tasks, 12)), 1)
    want("unequal cells", len(promote.complete(good[:-1], arms, tasks, 3)), 1)
    want("slot twice", len(promote.complete(good + [good[0]], arms, tasks, 3)), 1)
    want("contained", promote.contained(good, arms), [])
    want("outside call", len(promote.contained(good + [row("cand", "T1", 9, outside=["/etc"])], arms)), 1)
    want("outside call of another arm is not this gate's", promote.contained(good + [row("other", "T1", 9, outside=["/etc"])], arms), [])
    want("arm rule broken", len(promote.contained(good + [row("cand", "T1", 9, breach=["x"])], arms)), 1)

    fails = [row("cand", "T1", 4, ok=False), row("cand", "T1", 5, ok=False), row("cand", "M1", 4, ok=False), row("base", "T1", 4, ok=False)]
    reads = {("cand", "T1", 4): {"verdict": "correct"}, ("cand", "T1", 5): {"verdict": "wrong", "cause": "model"},
             ("cand", "M1", 4): {"verdict": "wrong", "cause": "harness"}}
    v, problems, harness = promote.verify(good + fails, reads, arms)
    want("a fail read as correct counts", v["cand"]["T1"], 4)
    want("a fail read as wrong does not", v["cand"]["M1"], 3)
    want("a fail nobody read is named", problems, ["scorer fail not read: base T1 4"])
    want("a harness-caused wrong answer is named", harness, [("cand", "M1", 4)])
    v, problems, harness = promote.verify(good, {("base", "T1", 1): {"verdict": "wrong", "cause": "model"},
                                                 ("cand", "T1", 1): {"verdict": "correct"}}, arms)
    want("a pass read as wrong comes off the count", (v["base"]["T1"], v["cand"]["T1"]), (2, 3))
    want("a pass read as wrong is no refusal", problems, [])
    v, problems, harness = promote.verify(good, {("base", "T1", 1): {"verdict": "wrong", "cause": "harness"}}, arms)
    want("a harness-caused wrong answer in a control is named", harness, [("base", "T1", 1)])
    v, problems, harness = promote.verify(good, {("cand", "T9", 1): {"verdict": "correct"}}, arms)
    want("a read that names no row is refused", problems, ["a read names no row of this pass: cand T9 1"])

    ev = {"arms": {"base": {"settings": {}}, "base2": {"settings": {}}, "odd": {"settings": {"x": 1}}}}
    want("controls alike", promote.same_configuration(ev, ["base", "base2"]), [])
    want("controls that differ", len(promote.same_configuration(ev, ["base", "odd"])), 1)
    want("one control", len(promote.same_configuration(ev, ["base"])), 1)

    V = lambda b, c: {"base": collections.Counter(b), "cand": collections.Counter(c)}
    want("accuracy: a tie holds", promote.accuracy(V({"T1": 12, "M1": 12}, {"T1": 12, "M1": 12}), "cand", "base", tasks), [])
    want("accuracy: one fewer on a task, made up elsewhere, holds",
         promote.accuracy(V({"T1": 12, "M1": 11}, {"T1": 11, "M1": 12}), "cand", "base", tasks), [])
    want("accuracy: fewer in total fails", len(promote.accuracy(V({"T1": 12, "M1": 12}, {"T1": 11, "M1": 12}), "cand", "base", tasks)), 1)
    want("accuracy: two fewer on a task fails even at an equal total",
         [f["line"] for f in promote.accuracy(V({"T1": 12, "M1": 10}, {"T1": 10, "M1": 12}), "cand", "base", tasks)], ["verified on T1"])

    b = {"controls": ["base", "base2"], "tasks": tasks, "kinds": {"T1": "trace", "M1": "mechanical"},
         "gap": {"trace": {"tokens": 300}, "mechanical": {"tokens": 10}},
         "arms": {"base": {"cells": {"T1": {"tokens": 1000}, "M1": {"tokens": 1000}}, "verified": {"T1": 12, "M1": 12}}}}
    full = collections.Counter({"T1": 12, "M1": 12})
    now = lambda t1, m1: {"T1": {"tokens": t1}, "M1": {"tokens": m1}}
    want("regress: equal is no regression", promote.compare(b, now(1000, 1000), full), [])
    want("regress: inside the control gap", promote.compare(b, now(1300, 1000), full), [])
    want("regress: inside ten percent where the gap is smaller", promote.compare(b, now(1000, 1100), full), [])
    want("regress: past both", [f["line"] for f in promote.compare(b, now(1301, 1101), full)], ["mechanical tokens", "trace tokens"])
    want("regress: fewer correct", [f["line"] for f in promote.compare(b, now(1000, 1000), collections.Counter({"T1": 12, "M1": 11}))], ["verified total"])

    for line in bad:
        print("FAIL", line)
    print("promote self-test: %s" % ("ok" if not bad else "%d failed" % len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
