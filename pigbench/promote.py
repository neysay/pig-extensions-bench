"""Promotion: the gate an arm passes to become the shipped default, the ledger
of promotions, the baseline of a new default, and the regression check against it.

A base arm is always "the shipped default on a frozen tree, with no settings".
Promoting an arm means changing the shipped default to what the arm ran with;
this file decides whether that is allowed and records it. It never edits the
harness or eval.json.

    python3 -m pigbench.promote gate     <eval-dir> <arm> --results F [--reads R] [--carrier TEXT]
                                         [--approve "who: why"] [--record]
    python3 -m pigbench.promote baseline <eval-dir> --results F [--reads R] [--record]
    python3 -m pigbench.promote regress  <eval-dir> --results F [--reads R] [--baseline B]

--reads is the human read of the scorer's marks, a JSON list of
    {"arm", "task", "run", "verdict": "correct" | "wrong", "cause": "scorer" | "model" | "harness", "note"}
A fail without a read stops every command, and so does a read that names no row
of the pass. Accuracy is counted on the verified score: the scorer's passes
plus the fails a reader found correct, less the passes a reader found wrong.

gate      refuses unless the pass is one comparison (one tree, corpus, tasks, pig version,
          scorer, model, config, bench and eval), is complete and large enough, kept to its
          directories, and the arm meets the eval's lines and CRITERIA section
          12 on the verified score. --approve records a human decision to
          promote past a failed token line, with the measured figure and the
          bar. Accuracy has no override, and neither has a wrong answer a
          reader put down to the harness, in the candidate or in a control.
          --record appends to <eval-dir>/promotions.jsonl.
baseline  stores the controls of a pass as <eval-dir>/baselines/baseline-<tree>.json.
regress   compares the first control of a later pass with a stored baseline and
          refuses a comparison where corpus, tasks, scorer or model differ.
          The tree, the pig version and the config, bench and eval hashes may
          differ, since "did this change cost anything" is the question; each
          difference is printed, and when more than one moved the result does
          not say which one did it.

Exit status: 0 allowed or no regression, 1 refused or regressed, 2 usage.
"""
import collections, datetime, hashlib, json, os, statistics, sys

from pigbench import audit

# One value of each across a pass, or it is not one comparison. config_sha,
# bench_sha and eval_sha are written by the runner from snapshots taken when the
# pass starts; rows from before they existed carry none, which is one value.
SAME = ("tree", "corpus", "tasks_sha", "scorer_sha", "model", "pig", "config_sha", "bench_sha", "eval_sha")
# "model" in a row is the parent's --model. The model a child answered on is
# checked per row from its session (audit.wrong_model): a mismatch is an arm
# breach, which `contained` refuses.
# What a later pass may differ in from its baseline: these are the changes
# regress exists to measure, or (bench, eval) ones tasks_sha and scorer_sha
# already cover where they matter. Each difference is printed.
MAY_DIFFER = ("tree", "pig", "config_sha", "bench_sha", "eval_sha")
PROMOTION_RUNS = 12  # 5 runs left 21.5% between two identical controls (pass 6); 12 is the smallest count trusted


def identity(results):
    """The values of the SAME fields over a results file: {field: {value: rows}}."""
    seen = {k: collections.Counter() for k in SAME}
    for line in open(results):
        if line.strip():
            r = json.loads(line)
            for k in SAME:
                seen[k][str(r.get(k))] += 1
    return {k: dict(v) for k, v in seen.items()}


def one_comparison(ident, fields=SAME):
    """Problems that make a pass more than one comparison: a field with two values."""
    return ["%s has %d values: %s" % (k, len(ident[k]), ident[k]) for k in fields if len(ident[k]) != 1]


def load_reads(path):
    if not path:
        return {}
    out = {}
    for x in json.load(open(path)):
        if x.get("verdict") not in ("correct", "wrong"):
            raise SystemExit("read of %s %s %s: verdict must be correct or wrong" % (x.get("arm"), x.get("task"), x.get("run")))
        if x["verdict"] == "wrong" and x.get("cause") not in ("model", "harness"):
            raise SystemExit("read of %s %s %s: a wrong answer needs cause model or harness" % (x.get("arm"), x.get("task"), x.get("run")))
        out[(x["arm"], x["task"], int(x["run"]))] = x
    return out


def verify(good, reads, arms):
    """Apply the reads to the scorer's marks.

    Returns (verified, problems, harness). verified[arm][task] is the count of
    correct runs after the read. problems are refusals: a scorer fail nobody
    has read, and a read that names no row of the pass (a typo must not pass in
    silence). harness lists wrong answers a reader put down to the harness.

    A read may also name a row the scorer passed. "wrong" there is a scorer
    false pass and takes the run off the count; "correct" records that a
    sampled pass was read and changes nothing.
    """
    verified = {a: collections.Counter() for a in arms}
    problems, harness = [], []
    keys = {(r["arm"], r["task"], r["run"]) for r in good}
    problems += ["a read names no row of this pass: %s %s %s" % k for k in sorted(reads) if k not in keys]
    for r in good:
        if r["arm"] not in verified:
            continue
        key = (r["arm"], r["task"], r["run"])
        read = reads.get(key)
        if read is None:
            if r["ok"]:
                verified[r["arm"]][r["task"]] += 1
            else:
                problems.append("scorer fail not read: %s %s %s" % key)
        elif read["verdict"] == "correct":
            verified[r["arm"]][r["task"]] += 1
        elif read.get("cause") == "harness":
            harness.append(key)
    return verified, problems, harness


def accuracy(verified, arm, base, tasks, slack=1):
    """CRITERIA section 12 on verified counts. Returns the list of failures (empty: holds).

    Fails if the arm has fewer verified-correct runs than base in total, or
    more than `slack` fewer on one task.
    """
    fails = []
    a, b = sum(verified[arm][t] for t in tasks), sum(verified[base][t] for t in tasks)
    if not audit.no_fewer(a, b):
        fails.append({"line": "verified total", "measured": a, "bar": b})
    for t in tasks:
        if verified[arm][t] < verified[base][t] - slack:
            fails.append({"line": "verified on %s" % t, "measured": verified[arm][t], "bar": verified[base][t] - slack})
    return fails


def complete(good, arms, tasks, need):
    """Problems with the shape of a pass: unequal cells, or fewer runs than `need`."""
    n = {(a, t): len({r["run"] for r in good if r["arm"] == a and r["task"] == t}) for a in arms for t in tasks}
    sizes = set(n.values())
    out = []
    if len(sizes) != 1:
        out.append("run counts differ across cells: %s" % {"%s %s" % k: v for k, v in sorted(n.items())})
    elif min(sizes) < need:
        out.append("%d runs a cell; %d are needed" % (min(sizes), need))
    twice = [k for k, v in collections.Counter((r["arm"], r["task"], r["run"]) for r in good).items() if v > 1]
    if twice:
        out.append("slots filled twice: %s" % twice)
    return out


def contained(good, arms):
    """Rows of these arms that must not count: a call outside the run directory or a broken arm rule."""
    out = ["%s %s %s called outside its run directory" % (r["arm"], r["task"], r["run"]) for r in good if r["arm"] in arms and r["outside"]]
    out += ["%s %s %s broke an arm rule: %s" % (r["arm"], r["task"], r["run"], r["arm_breach"]) for r in good if r["arm"] in arms and r["arm_breach"]]
    out += ["%s %s %s: the row and its session disagree" % (r["arm"], r["task"], r["run"]) for r in good
            if r["arm"] in arms and (r["row_turns"] not in (None, r["turns"]) or r["row_tokens"] not in (None, r["tokens"]))]
    return out


def same_configuration(ev, controls):
    """Problems that make the gap between the controls not a noise floor: two controls that differ."""
    if len(controls) != 2:
        return ["an eval needs two controls; this one names %d" % len(controls)]
    a, b = (ev["arms"][c] for c in controls)
    return [] if a == b else ["the controls are not the same configuration: %s is %s, %s is %s" % (controls[0], a, controls[1], b)]


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()[:16]


def _load(ev_dir, results, reads_path):
    ev = audit.load_eval(ev_dir)
    good, void = audit.rows(ev, results)
    ident = identity(results)
    for k, mine in (("tasks_sha", ev["tasks_sha"]), ("scorer_sha", ev["scorer_sha"])):
        if list(ident[k]) != [mine]:
            raise SystemExit("the results were made with %s %s; the eval now has %s. Audit them with the eval as it was."
                             % (k, list(ident[k]), mine))
    return ev, good, void, ident, load_reads(reads_path)


def _kinds(ev, good):
    kinds = {t["id"]: t["kind"] for t in ev["task_list"]}
    tasks = [t["id"] for t in ev["task_list"] if any(r["task"] == t["id"] for r in good)]
    return kinds, tasks


def gate(ev_dir, arm, results, reads_path=None, approve=None, carrier=None, record=False, out=print):
    if record and not carrier:
        raise SystemExit("--record needs --carrier: the constant or setting that holds the shipped default")
    ev, good, void, ident, reads = _load(ev_dir, results, reads_path)
    controls = ev.get("controls") or []
    if arm not in ev["arms"] or arm in controls:
        raise SystemExit("%r is not a candidate arm of this eval (arms: %s; controls: %s)" % (arm, ", ".join(ev["arms"]), ", ".join(controls)))
    base, arms = controls[0], controls + [arm]
    kinds, tasks = _kinds(ev, good)
    need = ev.get("promotion_runs", PROMOTION_RUNS)
    hard = one_comparison(ident) + same_configuration(ev, controls) + complete(good, arms, tasks, need) + contained(good, arms)
    verified, problems, harness = verify(good, reads, arms)
    hard += problems
    # In the candidate it breaks section 12; in a control it handicaps the base
    # the candidate is measured against. Either way the pass cannot promote.
    hard += ["a reader put a wrong answer down to the harness: %s %s %s" % k for k in harness]
    soft = []
    if not hard:
        s = audit.summarise(ev, good, void)
        for kind, res in s["lines"].items():
            x = res["arms"].get(arm)
            if x is None:
                hard.append("the audit judged no %s tasks for %s" % (kind, arm))
                continue
            if "tokens" in res["judged_lines"] and not x["tokens"]:
                soft.append({"line": "%s tokens, share of %s" % (kind, base), "measured": x["tokens_share"], "bar": x["tokens_bar"]})
            for name in res["judged_lines"]:
                # Accuracy is judged below on the verified score, not on the scorer's marks.
                if name in ("tokens", "facts", "total_correct") or x[name]:
                    continue
                soft.append({"line": "%s %s" % (kind, name), "measured": False, "bar": True})
        slack = (ev.get("lines") or {}).get("facts_within_runs_of_base", 1)
        # Accuracy is not a trade-off a person may approve: fewer correct
        # answers than base is what a promotion exists to exclude.
        hard += ["accuracy, %s: measured %s, bar %s (no override)" % (f["line"], f["measured"], f["bar"])
                 for f in accuracy(verified, arm, base, tasks, slack)]
    for h in hard:
        out("REFUSED  " + h)
    for f in soft:
        out("%s  %s: measured %s, bar %s" % ("OVERRIDDEN" if approve and not hard else "FAILS", f["line"], f["measured"], f["bar"]))
    allowed = not hard and (not soft or bool(approve))
    entry = {"date": datetime.date.today().isoformat(), "eval": ev["name"], "arm": arm,
             "settings": ev["arms"][arm].get("settings") or {}, "arm_tree": ev["arms"][arm].get("tree"),
             "carrier": carrier, "results": os.path.basename(results), "results_sha": sha(results),
             "reads_sha": sha(reads_path) if reads_path else None,
             "runs": need if hard else len({r["run"] for r in good if r["arm"] == arm and r["task"] == tasks[0]}),
             "verified": {a: sum(verified[a].values()) for a in arms}, "overridden": soft if approve else [],
             "approve": approve, "allowed": allowed}
    entry.update({k: (list(ident[k])[0] if len(ident[k]) == 1 else sorted(ident[k])) for k in SAME})
    out("%s: %s against %s, verified %s" % ("ALLOWED" if allowed else "NOT ALLOWED", arm, base, entry["verified"]))
    if allowed and record:
        with open(os.path.join(ev_dir, "promotions.jsonl"), "a") as f:
            f.write(json.dumps(entry, sort_keys=True) + "\n")
        out("recorded in %s" % os.path.join(ev_dir, "promotions.jsonl"))
    return allowed, entry


def _cells(good, arm, tasks):
    cell = lambda t, k: [r[k] for r in good if r["arm"] == arm and r["task"] == t]
    return {t: {"n": len(cell(t, "tokens")), "tokens": sum(cell(t, "tokens")), "turns": sum(cell(t, "turns")),
                "seconds": round(sum(x or 0 for x in cell(t, "seconds")), 1),
                "tokens_median": statistics.median(cell(t, "tokens")) if cell(t, "tokens") else None} for t in tasks}


def baseline(ev_dir, results, reads_path=None, record=False, out=print):
    ev, good, void, ident, reads = _load(ev_dir, results, reads_path)
    controls = ev.get("controls") or []
    kinds, tasks = _kinds(ev, good)
    hard = one_comparison(ident) + complete(good, controls, tasks, ev.get("promotion_runs", PROMOTION_RUNS)) + contained(good, controls)
    hard += same_configuration(ev, controls)
    verified, problems, harness = verify(good, reads, controls)
    hard += problems
    hard += ["a reader put a wrong answer down to the harness: %s %s %s" % k for k in harness]
    for h in hard:
        out("REFUSED  " + h)
    if hard:
        return False, None
    b = {"eval": ev["name"], "date": datetime.date.today().isoformat(), "results": os.path.basename(results),
         "results_sha": sha(results), "controls": controls, "tasks": tasks, "kinds": {t: kinds[t] for t in tasks},
         "arms": {c: {"cells": _cells(good, c, tasks), "verified": dict(verified[c])} for c in controls}}
    b.update({k: list(ident[k])[0] for k in SAME})
    b["gap"] = {}
    for kind in sorted(set(b["kinds"].values())):
        ts = [t for t in tasks if kinds[t] == kind]
        tot = lambda c, k: sum(b["arms"][c]["cells"][t][k] for t in ts)
        b["gap"][kind] = {k: abs(tot(controls[0], k) - tot(controls[1], k)) for k in ("tokens", "turns", "seconds")}
        out("%-10s %s tokens %d  %s tokens %d  gap %d (%.1f%%)" % (kind, controls[0], tot(controls[0], "tokens"), controls[1],
            tot(controls[1], "tokens"), b["gap"][kind]["tokens"], 100.0 * b["gap"][kind]["tokens"] / max(1, tot(controls[0], "tokens"))))
    out("verified: %s" % {c: sum(verified[c].values()) for c in controls})
    if record:
        path = os.path.join(ev_dir, "baselines", "baseline-%s.json" % b["tree"])
        json.dump(b, open(path, "w"), indent=1, sort_keys=True)
        out("stored %s" % path)
    return True, b


def compare(b, now, verified, factor=1.1, slack=1):
    """A later base against a baseline. Returns the failures (empty: no regression).

    Tokens per task kind may rise to the larger of factor x baseline and
    baseline + the baseline's own control gap. Accuracy is section 12.
    """
    base, fails = b["controls"][0], []
    for kind in sorted(set(b["kinds"].values())):
        ts = [t for t in b["tasks"] if b["kinds"][t] == kind]
        was = sum(b["arms"][base]["cells"][t]["tokens"] for t in ts)
        new = sum(now[t]["tokens"] for t in ts)
        bar = max(factor * was, was + b["gap"][kind]["tokens"])
        if new > bar:
            fails.append({"line": "%s tokens" % kind, "measured": new, "bar": int(bar), "baseline": was})
    old = {"was": collections.Counter(b["arms"][base]["verified"]), "now": verified}
    fails += accuracy(old, "now", "was", b["tasks"], slack)
    return fails


def regress(ev_dir, results, reads_path=None, baseline_path=None, out=print):
    ev, good, void, ident, reads = _load(ev_dir, results, reads_path)
    if not baseline_path:
        found = sorted((f for f in os.listdir(os.path.join(ev_dir, "baselines")) if f.startswith("baseline-")),
                       key=lambda f: os.path.getmtime(os.path.join(ev_dir, "baselines", f)))
        if not found:
            raise SystemExit("no baseline stored in %s/baselines" % ev_dir)
        baseline_path = os.path.join(ev_dir, "baselines", found[-1])
    b = json.load(open(baseline_path))
    base = b["controls"][0]
    hard = one_comparison(ident)
    hard += ["%s differs from the baseline's: %s, baseline %s" % (k, list(ident[k]), b[k])
             for k in SAME if k not in MAY_DIFFER and list(ident[k]) != [str(b.get(k))]]
    n = {b["arms"][base]["cells"][t]["n"] for t in b["tasks"]}
    hard += complete(good, [base], b["tasks"], max(n)) + contained(good, [base])
    verified, problems, harness = verify(good, reads, [base])
    hard += problems
    hard += ["a reader put a wrong answer down to the harness: %s %s %s" % k for k in harness]
    if not hard and {len({r["run"] for r in good if r["arm"] == base and r["task"] == t}) for t in b["tasks"]} != n:
        hard.append("run counts differ from the baseline's %s a cell" % sorted(n))
    for h in hard:
        out("REFUSED  " + h)
    if hard:
        return False
    L = ev.get("lines") or {}
    fails = compare(b, _cells(good, base, b["tasks"]), verified[base], L.get("no_worse_factor", 1.1), L.get("facts_within_runs_of_base", 1))
    for f in fails:
        out("REGRESSED  %s: measured %s, bar %s" % (f["line"], f["measured"], f["bar"]))
    moved = ["%s %s (baseline %s)" % (k, list(ident[k])[0], b.get(k)) for k in MAY_DIFFER if list(ident[k]) != [str(b.get(k))]]
    out("%s against the baseline of tree %s, pig %s. Differs in: %s" % ("REGRESSION" if fails else "no regression",
        b["tree"], b.get("pig"), "; ".join(moved) or "nothing"))
    if len(moved) > 1:
        out("more than one thing moved, so the result does not say which one did it")
    return not fails


def main(argv):
    def opt(name):
        return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else None
    if len(argv) < 2 or argv[0] not in ("gate", "baseline", "regress") or not opt("--results"):
        print(__doc__)
        return 2
    if argv[0] == "gate":
        if len(argv) < 3 or argv[2].startswith("--"):
            print(__doc__)
            return 2
        ok, _ = gate(argv[1], argv[2], opt("--results"), opt("--reads"), opt("--approve"), opt("--carrier"), "--record" in argv)
    elif argv[0] == "baseline":
        ok, _ = baseline(argv[1], opt("--results"), opt("--reads"), "--record" in argv)
    else:
        ok = regress(argv[1], opt("--results"), opt("--reads"), opt("--baseline"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
