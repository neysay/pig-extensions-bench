"""Audit a results file against the session files it points at.

    python3 -m pigbench.audit evals/codemode <journal>/results.jsonl [--json out.json] [--wrong]

Nothing is taken from a row except which run it is, its status, where its
session file is, and the parent's details.answer. Turns, tokens and scores are
recounted here. The verdict lines come from the eval's eval.json.
"""
import collections, hashlib, importlib, json, os, statistics, sys
from . import session


def load_eval(path):
    ev = json.load(open(os.path.join(path, "eval.json")))
    ev["dir"] = path
    tasks_path = os.path.join(path, ev["tasks"])
    ev["task_list"] = json.load(open(tasks_path))
    ev["tasks_sha"] = hashlib.sha256(open(tasks_path, "rb").read()).hexdigest()[:16]
    mod = importlib.import_module("pigbench.scorers." + ev["scorer"])
    ev["score"] = mod.score
    ev["scorer_sha"] = hashlib.sha256(open(mod.__file__, "rb").read()).hexdigest()[:16]
    return ev


def void_reasons(ev, arm, s, status=None):
    """Why a run does not measure its arm, from the eval's void rules.

    Rules (eval.json "void", a list; "arms" is a list or "*"):
      status             {"is": "cancelled"}       the run's status
      tool_declared      {"tools": [...]}          the child's declared tools include these
      tool_not_called    {"tools": [...]}          the child never called these
      direct_calls_only  {"tools": [...]}          the child called nothing outside these
      max_first_request  {"tokens": N}             the first request is at most N tokens

    One rule needs no entry: a child that answered on a model other than the
    eval's "model" did not measure the eval. The parent is started with
    --model, but a child with no model pinned runs on the host's default
    (settings.json), so the two differ whenever that default is changed.
    """
    out = wrong_model(ev, s)
    declared = {t.get("name") for t in s["system"]["tools"]} if s else set()
    for rule in ev.get("void") or []:
        if rule.get("arms") != "*" and arm not in (rule.get("arms") or []):
            continue
        kind, why = rule["rule"], rule.get("reason") or rule["rule"]
        if kind == "status":
            hit = status == rule["is"]
        elif not s:
            continue
        elif kind == "tool_declared":
            hit = bool(declared) and not set(rule["tools"]) <= declared
        elif kind == "tool_not_called":
            hit = any(s["names"].get(n) for n in rule["tools"])
        elif kind == "direct_calls_only":
            hit = bool(set(s["names"]) - set(rule["tools"]))
        elif kind == "max_first_request":
            hit = s["first"] > rule["tokens"]
        else:
            raise ValueError("unknown void rule %r" % kind)
        if hit:
            out.append(why)
    return out


def wrong_model(ev, s):
    """["the child ran on X; the eval names Y"] when a session's model is not the eval's, else []."""
    want = ev.get("model")
    ran = sorted((s or {}).get("models") or {})
    if not want or not ran or ran == [want]:
        return []
    return ["the child ran on %s; the eval names %s" % (", ".join(ran), want)]


def find_session(path, results):
    """A row's session file, or the copy kept beside the results (child-sessions/<name>) once the original is gone."""
    if path and os.path.isfile(path) and not os.environ.get("PIGBENCH_KEPT_ONLY"):
        return path
    here = os.path.dirname(os.path.abspath(results))
    kept = os.path.join(here, "child-sessions", os.path.basename(path or "-"))
    if os.path.isfile(kept):
        return kept
    # A pass made before the data left the bench (2026-12-10) recorded paths
    # under <bench>/work/<eval>/sessions; the sessions now sit beside the
    # results, in the journal.
    for top in ("sessions", "sessions-scout"):
        mark = "/%s/" % top
        if path and mark in path:
            moved = os.path.join(here, top, path.split(mark, 1)[1])
            if os.path.isfile(moved):
                return moved
    return path or ""


def rows(ev, results):
    tasks = {t["id"]: t for t in ev["task_list"]}
    good, void = [], []
    for line in open(results):
        if not line.strip():
            continue
        r = json.loads(line)
        key = dict(arm=r.get("arm"), task=r.get("task"), run=r.get("run"), status=r.get("status"), tree=r.get("tree"))
        path = find_session(r.get("sessionFile"), results)
        early = void_reasons(ev, r.get("arm"), None, r.get("status"))
        if r.get("void") or early:
            void.append(dict(key, reason="; ".join(early) or r.get("void"), turns=r.get("child_turns"), tokens=r.get("child_tokens"),
                             walled=session.wall_refusals(path) if os.path.isfile(path) else []))
            continue
        if r.get("task") not in tasks:
            continue
        if not os.path.isfile(path):
            void.append(dict(key, reason="session file missing: %s" % path))
            continue
        s = session.read(path)
        task = tasks[r["task"]]
        answer = ((r.get("details") or {}).get("answer")) or ""
        scored = answer if (task.get("scored") or ev["scored"].get(task["kind"])) == "answer" else s["report"]
        key.update(turns=s["turns"], calls=s["calls"], tokens=s["tokens"], first=s["first"], last=s["last"],
                   seconds=r.get("seconds"), answer=answer, report=s["report"],
                   score=ev["score"](scored, task), ok=ev["score"](scored, task)["ok"],
                   ok_answer=ev["score"](answer, task)["ok"], ok_report=ev["score"](s["report"], task)["ok"],
                   scripts=len(s["scripts"]), failed=sum(q["error"] for q in s["scripts"]),
                   cut=sum(q["cut"] for q in s["scripts"]), refused=sum(q["refused"] for q in s["scripts"]),
                   row_turns=r.get("child_turns"), row_tokens=r.get("child_tokens"),
                   arm_breach=void_reasons(ev, r["arm"], s, r.get("status")), session=path,
                   broken=session.broken_tools(path), walled=session.wall_refusals(path),
                   outside=session.outside_calls(path, (ev.get("contained") or {}).get("allow") or []))
        good.append(key)
    return good, void


def summarise(ev, good, void):
    arms = [a for a in ev["arms"] if any(r["arm"] == a for r in good)]
    tasks = [t["id"] for t in ev["task_list"] if any(r["task"] == t["id"] for r in good)]
    kinds = {t["id"]: t["kind"] for t in ev["task_list"]}
    cell = lambda a, t: [r for r in good if r["arm"] == a and r["task"] == t]
    med = lambda xs: statistics.median(xs) if xs else None
    out = {"eval": ev["name"], "tasks_sha": ev["tasks_sha"], "scorer": ev["scorer"], "scorer_sha": ev["scorer_sha"],
           "valid": len(good), "void": void, "trees": dict(collections.Counter(r["tree"] for r in good)),
           "slots_missing": [(a, t, n) for t in tasks for a in arms for n in range(1, ev["runs"] + 1)
                             if not any(r["run"] == n for r in cell(a, t))],
           "slots_twice": [k for k, v in collections.Counter((r["arm"], r["task"], r["run"]) for r in good).items() if v > 1],
           "row_mismatch": [(r["arm"], r["task"], r["run"]) for r in good
                            if r["row_turns"] not in (None, r["turns"]) or r["row_tokens"] not in (None, r["tokens"])],
           "arm_breach": [(r["arm"], r["task"], r["run"], r["arm_breach"]) for r in good if r["arm_breach"]],
           "outside": {a: sorted((r["task"], r["run"], len(r["outside"])) for r in good if r["arm"] == a and r["outside"]) for a in arms},
           "broken": {a: sorted((r["task"], r["run"], len(r["broken"])) for r in good if r["arm"] == a and r["broken"]) for a in arms},
           # Counted over void rows too: a refused step out voids its row, and
           # the attempt must still show per arm.
           "walled": {a: sorted((r["task"], r["run"], len(r["walled"])) for r in good + void if r["arm"] == a and r.get("walled")) for a in arms},
           "first_request": {a: [min(r["first"] for r in good if r["arm"] == a), max(r["first"] for r in good if r["arm"] == a)] for a in arms},
           "per_task": {}, "sum": {}, "scripts": {}, "lines": {}, "arms": arms, "tasks": tasks}
    for t in tasks:
        out["per_task"][t] = {a: {"n": len(cell(a, t)), "tokens": med([r["tokens"] for r in cell(a, t)]),
                                  "turns": med([r["turns"] for r in cell(a, t)]), "seconds": med([r["seconds"] for r in cell(a, t)]),
                                  "turn_spread": sorted(r["turns"] for r in cell(a, t)),
                                  "correct": sum(r["ok"] for r in cell(a, t)),
                                  "correct_answer": sum(r["ok_answer"] for r in cell(a, t)),
                                  "correct_report": sum(r["ok_report"] for r in cell(a, t))} for a in arms}
    for kind in sorted(set(kinds[t] for t in tasks)):
        ts = [t for t in tasks if kinds[t] == kind]
        out["sum"][kind] = {a: {k: sum(out["per_task"][t][a][k] or 0 for t in ts) for k in ("tokens", "turns", "seconds", "correct")} for a in arms}
    for a in arms:
        mine = [r for r in good if r["arm"] == a]
        out["scripts"][a] = {"runs": len(mine), "runs_with_script": sum(1 for r in mine if r["scripts"]),
                             "scripts": sum(r["scripts"] for r in mine), "failed": sum(r["failed"] for r in mine),
                             "cut": sum(r["cut"] for r in mine), "calls_per_turn": round(sum(r["calls"] for r in mine) / max(1, sum(r["turns"] for r in mine)), 2),
                             "refused": [(r["task"], r["run"], r["refused"]) for r in mine if r["refused"]],
                             "final_context": med([r["last"] for r in mine])}
    L, controls = ev.get("lines") or {}, [c for c in ev.get("controls", []) if c in arms]
    if len(controls) == 2 and L:
        b, b2 = controls
        for kind, S in out["sum"].items():
            ts = [t for t in tasks if kinds[t] == kind]
            gap_tok, gap_turn = abs(S[b]["tokens"] - S[b2]["tokens"]), abs(S[b]["turns"] - S[b2]["turns"])
            within = L.get("judge_task_only_if_controls_within", 1)
            judged = [t for t in ts if abs(out["per_task"][t][b]["correct"] - out["per_task"][t][b2]["correct"]) <= within]
            res = {"control_gap": {"tokens": gap_tok, "turns": gap_turn}, "judged_tasks": judged, "arms": {},
                   "judged_lines": (ev.get("judged") or {}).get(kind) or ["tokens", "turns", "effect", "facts"]}
            bar = token_bar(L, kind)
            if bar is None and "tokens" in res["judged_lines"]:
                raise SystemExit("eval.json judges %s tasks on tokens but lines has no tokens_max_share_of_base for them "
                                 "(lines.group_lines.%s or lines)" % (kind, kind))
            for a in arms:
                if a in controls:
                    continue
                slack = L.get("facts_within_runs_of_base", 1)
                short = [(t, out["per_task"][t][a]["correct"], out["per_task"][t][b]["correct"]) for t in judged
                         if out["per_task"][t][a]["correct"] < out["per_task"][t][b]["correct"] - slack]
                res["arms"][a] = {
                    "tokens_share": round(S[a]["tokens"] / S[b]["tokens"], 3) if S[b]["tokens"] else None,
                    "tokens_bar": bar,
                    "tokens": bar is not None and S[a]["tokens"] <= bar * S[b]["tokens"],
                    "turns": S[a]["turns"] <= S[b]["turns"] + (gap_turn if L.get("turns_within_control_gap") else 0),
                    "effect": (S[b]["tokens"] - S[a]["tokens"]) > L["effect_over_control_gaps"] * gap_tok,
                    "no_worse_tokens": S[a]["tokens"] <= max(L.get("no_worse_factor", 1.1) * S[b]["tokens"], S[b]["tokens"] + gap_tok),
                    "no_worse_turns": S[a]["turns"] <= max(L.get("no_worse_factor", 1.1) * S[b]["turns"], S[b]["turns"] + gap_turn),
                    "facts": not short, "facts_short": short,
                    "total_correct_below_base": S[a]["correct"] < S[b]["correct"],
                    "total_correct": no_fewer(S[a]["correct"], S[b]["correct"])}
                res["arms"][a]["passes"] = all(res["arms"][a][k] for k in res["judged_lines"])
            out["lines"][kind] = res
    return out


def no_fewer(arm, base):
    """CRITERIA section 12: an arm may not have fewer correct runs than base. A tie passes."""
    return arm >= base


def token_bar(lines, kind):
    """The most an arm's tokens may be, as a share of base, for one task kind.

    lines.group_lines.<kind>.tokens_max_share_of_base if the eval sets it, else
    the one figure for every kind, else None (CRITERIA section 19 retired the
    single 0.75 for per-kind bars).
    """
    own = ((lines.get("group_lines") or {}).get(kind) or {}).get("tokens_max_share_of_base")
    return own if own is not None else lines.get("tokens_max_share_of_base")


def text(s):
    w = ["eval %s  tasks %s  scorer %s %s" % (s["eval"], s["tasks_sha"], s["scorer"], s["scorer_sha"]),
         "valid %d  void %d  trees %s" % (s["valid"], len(s["void"]), s["trees"])]
    for v in s["void"]:
        w.append("  VOID %s %s %s: %s (turns %s, tokens %s)" % (v["arm"], v["task"], v["run"], v["reason"], v.get("turns"), v.get("tokens")))
    for k in ("slots_missing", "slots_twice", "row_mismatch", "arm_breach"):
        w.append("%s: %s" % (k, s[k] or "none"))
    left = sum(len(v) for v in s["outside"].values())
    w.append("runs that made calls outside their own directory: %d of %d%s" % (left, s["valid"], "" if not left else "  <- NOT CONTAINED, these runs may have seen other runs or the answers"))
    for a, v in s["outside"].items():
        if v:
            w.append("  %-9s %d runs: %s" % (a, len(v), v))
    hurt = sum(len(v) for v in s["broken"].values())
    w.append("runs with a tool broken by the environment: %d of %d%s" % (hurt, s["valid"], "" if not hurt else "  <- NOT THE HARNESS AS USED: " + str({a: len(v) for a, v in s["broken"].items() if v})))
    walled = {a: v for a, v in s.get("walled", {}).items() if v}
    w.append("runs, valid or void, with a step out of the repository refused by the sandbox: %d of %d%s" % (sum(len(v) for v in walled.values()), s["valid"] + len(s["void"]), "" if not walled else "  " + str(walled)))
    w.append("first request tokens: %s" % s["first_request"])
    arms = s["arms"]
    w.append("\n%-10s" % "" + "".join("%12s" % a for a in arms))
    for t in s["tasks"]:
        for k in ("tokens", "turns", "correct"):
            w.append("%-10s" % (t + " " + k) + "".join("%12s" % s["per_task"][t][a][k] for a in arms))
    for kind, S in s["sum"].items():
        for k in ("tokens", "turns", "seconds", "correct"):
            w.append("%-10s" % (kind[:4] + " " + k) + "".join("%12s" % (round(S[a][k], 1) if isinstance(S[a][k], float) else S[a][k]) for a in arms))
    for a, x in s["scripts"].items():
        w.append("scripts %-9s %s" % (a, x))
    for kind, res in s["lines"].items():
        w.append("\nlines, %s tasks: control gap %s, tasks judged on facts %s" % (kind, res["control_gap"], res["judged_tasks"]))
        for a, x in res["arms"].items():
            w.append("  %-9s share %s  %s  => %s %s" % (
                a, x["tokens_share"], " ".join("%s:%s" % (k, x[k]) for k in res["judged_lines"]),
                "passes" if x["passes"] else "FAILS", x["facts_short"] or ""))
    return "\n".join(w)


def main(argv):
    if len(argv) < 2:
        sys.exit(__doc__)
    ev = load_eval(argv[0])
    good, void = rows(ev, argv[1])
    s = summarise(ev, good, void)
    print(text(s))
    if "--wrong" in argv:
        print("\nmarked wrong (every one of these must be read):")
        for r in good:
            if not r["ok"]:
                print(" ", r["arm"], r["task"], r["run"], "missing", r["score"]["missing"], "extra", r["score"]["extra"], "|", r["answer"][:300])
    if "--json" in argv:
        json.dump({"summary": s, "rows": good}, open(argv[argv.index("--json") + 1], "w"), indent=1, default=str)


if __name__ == "__main__":
    main(sys.argv[1:])
