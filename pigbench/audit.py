"""Audit a results file against the session files it points at.

    python3 -m pigbench.audit evals/codemode <journal>/results.jsonl [--json out.json] [--wrong]

Nothing is taken from a row except which run it is, its status, where its
session file is, and the parent's details.answer. Turns, tokens and scores are
recounted here. The verdict lines come from the eval's eval.json.
"""
import collections, hashlib, importlib, json, os, statistics, sys
from . import session


def load_eval(path, model=None):
    """An eval as the runner and the audit read it.

    Three fields have defaults that are the bench as it was before a second
    eval existed, so an eval.json that names none of them runs as it always
    did: "subject" is "child" (the session a row measures is the one the
    eval's tool spawned; "parent" measures the session that was asked),
    "models" is the one "model", and "stop" is "end".

    "models" is an axis: a pass is one model, with its own results file, and
    `model` picks which. ev["model"] is always the model of this pass.
    """
    ev = json.load(open(os.path.join(path, "eval.json")))
    ev["dir"] = path
    ev["models"] = list(ev.get("models") or ([ev["model"]] if ev.get("model") else []))
    if not ev["models"]:
        raise SystemExit("eval.json names no model: give \"model\" or \"models\"")
    if model is not None and model not in ev["models"]:
        raise SystemExit("no model %r in this eval; its models are %s" % (model, ", ".join(ev["models"])))
    ev["model"] = model or ev.get("model") or ev["models"][0]
    ev["subject"] = ev.get("subject", "child")
    if ev["subject"] not in ("child", "parent"):
        raise SystemExit("eval.json subject is %r; it is \"child\" or \"parent\"" % ev["subject"])
    ev["stop"] = ev.get("stop", "end")
    if ev["stop"] not in ("end", "first_call", "decision"):
        raise SystemExit("eval.json stop is %r; it is \"end\", \"first_call\" or \"decision\"" % ev["stop"])
    tasks_path = os.path.join(path, ev["tasks"])
    ev["task_list"] = json.load(open(tasks_path))
    # What every task of the eval shares and a scorer needs: a scorer is given
    # the text and the task and nothing else. A task's own value wins.
    for task in ev["task_list"]:
        for key, value in (ev.get("task_defaults") or {}).items():
            task.setdefault(key, value)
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
    return ["the %s ran on %s; the eval names %s" % (ev.get("subject", "child"), ", ".join(ran), want)]


def model_slug(model):
    """A model's name as part of a file name: the id without its provider, safe characters only."""
    tail = str(model).split("/")[-1]
    return "".join(c if c.isalnum() or c in "._" else "-" for c in tail).strip("-") or "model"


def results_name(ev):
    """The default results file of a pass: results.jsonl, or one per model when the eval has several."""
    return "results.jsonl" if len(ev["models"]) < 2 else "results-%s.jsonl" % model_slug(ev["model"])


def slot_name(ev, arm, task, n):
    """The name of one slot's directories. An eval with one model keeps the names it always had."""
    name = "%s-%s-%s" % (arm, task, n)
    return name if len(ev["models"]) < 2 else "%s-%s" % (model_slug(ev["model"]), name)


def scored_text(ev, task, s, answer, path):
    """The text the scorer is given for one run.

    "scored" in the task, else in the eval by task kind, names it: "answer" is
    the parent's details.answer, "report" the subject's last text, and
    "first_call" the subject's first action as session.action_text writes it.
    """
    how = task.get("scored") or (ev.get("scored") or {}).get(task.get("kind", ""))
    if how == "first_call":
        return session.action_text(session.first_action(path) if path else None, ev.get("scored_args") or ())
    if how == "decision":
        return session.decision_text(opening(ev, path) if path else None, ev.get("scored_args") or ())
    if how == "answer":
        return answer
    return s["report"] if s else answer


SCRATCH_LINE = ("Scratch space: {path} is a directory for your temporary files. It is the only place outside the "
                "current directory you may write to; /tmp and the home directory are closed.")


def scratch_dir(run_dir):
    """A run's scratch directory: beside its working directory, inside its wall, gone with the run."""
    return os.path.join(os.path.dirname(os.path.realpath(run_dir)), "scratch")


def fair_paths(ev, path):
    """The paths outside its own directory a run may name without being void.

    The eval's contained.allow, and, for an eval that gives its runs a scratch
    directory ("scratch": true), that directory: the run was told to use it.
    """
    fair = list((ev.get("contained") or {}).get("allow") or [])
    if ev.get("scratch") and path:
        own = session.cwd(path)
        if own:
            fair.append(scratch_dir(own))
    return fair


def by_log(ev):
    """True for an eval whose refused attempts are read from the kernel's sandbox log (contained.by)."""
    return (ev.get("contained") or {}).get("by") == "sandbox_log"


def opening(ev, path):
    """The decision a session's opening ended at, by the eval's stop_on and window."""
    return session.decision(path, ev.get("stop_on") or (), ev.get("window", 3))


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
        # A results file is one model's pass. With several models in the eval,
        # the file says which one this is; promote refuses a file that mixes them.
        if len(ev["models"]) > 1 and r.get("model") in ev["models"]:
            ev["model"] = r["model"]
        key = dict(arm=r.get("arm"), task=r.get("task"), run=r.get("run"), status=r.get("status"), tree=r.get("tree"))
        path = find_session(r.get("sessionFile"), results)
        early = void_reasons(ev, r.get("arm"), None, r.get("status"))
        if by_log(ev):
            # The one thing the audit cannot recount: the kernel's log is gone
            # in days, so what the runner read from it is taken from the row.
            key.update(refused=r.get("refused") or [], refused_count=r.get("refused_count") or 0, refused_rest=r.get("refused_rest") or {})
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
        scored = scored_text(ev, task, s, answer, path)
        how = task.get("scored") or (ev.get("scored") or {}).get(task["kind"])
        key.update(turns=s["turns"], calls=s["calls"], tokens=s["tokens"], first=s["first"], last=s["last"],
                   seconds=r.get("seconds"), answer=answer, report=s["report"],
                   score=ev["score"](scored, task), ok=ev["score"](scored, task)["ok"],
                   # A choice has no answer line and no report to score a second way.
                   ok_answer=ev["score"](scored if how in ("first_call", "decision") else answer, task)["ok"],
                   ok_report=ev["score"](scored if how in ("first_call", "decision") else s["report"], task)["ok"],
                   scripts=len(s["scripts"]), failed=sum(q["error"] for q in s["scripts"]),
                   cut=sum(q["cut"] for q in s["scripts"]), refused=sum(q["refused"] for q in s["scripts"]),
                   row_turns=r.get("child_turns", r.get("subject_turns")), row_tokens=r.get("child_tokens", r.get("subject_tokens")),
                   arm_breach=void_reasons(ev, r["arm"], s, r.get("status")), session=path,
                   broken=session.broken_tools(path), walled=session.wall_refusals(path),
                   outside=session.outside_calls(path, fair_paths(ev, path)))
        if ev["subject"] == "parent":
            # What was scored is not in the row's answer, so the audit keeps it.
            key["scored"] = scored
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
    if by_log(ev):
        # Refused attempts, per arm, over valid and void rows: flagged, and the
        # row kept. "named" is the check from the other side: a run whose calls
        # name a path outside its directory while the kernel logged no refusal
        # for it. Each is one to read: the text match is loose, and a real one
        # would be a hole in the wall.
        every = good + void
        out["refused"] = {a: sorted((r["task"], r["run"], r["refused_count"]) for r in every if r["arm"] == a and r.get("refused_count")) for a in arms}
        out["refused_rest"] = {a: {k: sum((r.get("refused_rest") or {}).get(k, 0) for r in every if r["arm"] == a)
                                   for k in ("startup", "after", "metadata", "other", "ignored")} for a in arms}
        out["refused_paths"] = collections.Counter("%s %s" % (x["op"], x["path"]) for r in every for x in r.get("refused") or []).most_common(20)
        out["named"] = {a: sorted((r["task"], r["run"], [p for _, p in r["outside"]][:3]) for r in good
                                  if r["arm"] == a and r["outside"] and not r["refused_count"]) for a in arms}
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
                    "effect": (S[b]["tokens"] - S[a]["tokens"]) > L.get("effect_over_control_gaps", 2) * gap_tok,
                    "no_worse_tokens": S[a]["tokens"] <= max(L.get("no_worse_factor", 1.1) * S[b]["tokens"], S[b]["tokens"] + gap_tok),
                    "no_worse_turns": S[a]["turns"] <= max(L.get("no_worse_factor", 1.1) * S[b]["turns"], S[b]["turns"] + gap_turn),
                    "facts": not short, "facts_short": short,
                    "total_correct_below_base": S[a]["correct"] < S[b]["correct"],
                    "total_correct": no_fewer(S[a]["correct"], S[b]["correct"])}
                # A line a scorer's points decide ("points", "floor") is filled in below.
                res["arms"][a]["passes"] = all(res["arms"][a][k] for k in res["judged_lines"] if k in res["arms"][a])
            out["lines"][kind] = res
    # An eval scored on a choice: what each arm chose, per task, so a wrong
    # mark can be read as "went to explore" and not only as a count.
    if any("route" in (r.get("score") or {}) for r in good):
        out["choices"] = {t: {a: dict(collections.Counter("%s@%s" % (r["score"].get("route"), r["score"].get("turn")) for r in cell(a, t))) for a in arms} for t in tasks}
    # A scorer that gives points (a share of 1 for each run: how right, and how
    # soon) is judged on them. "points": the arm has no fewer than base, less
    # the gap between the controls. "floor": the arm has at least
    # lines.points_floor_share of the points there were to have.
    if any("points" in (r.get("score") or {}) for r in good):
        pts = lambda a, ts: round(sum(r["score"].get("points", 0) for r in good if r["arm"] == a and r["task"] in ts), 3)
        out["points"] = {}
        for kind in sorted(set(kinds[t] for t in tasks)):
            ts = [t for t in tasks if kinds[t] == kind]
            had = {a: pts(a, ts) for a in arms}
            could = {a: sum(len(cell(a, t)) for t in ts) for a in arms}
            out["points"][kind] = {"points": had, "of": could}
            res = out["lines"].get(kind)
            if not res:
                continue
            b, b2 = controls
            gap = round(abs(had[b] - had[b2]), 3)
            res["control_gap"]["points"] = gap
            floor = L.get("points_floor_share")
            for a, x in res["arms"].items():
                x["points_measured"] = had[a]
                x["points"] = had[a] >= had[b] - gap
                x["floor"] = floor is None or had[a] >= floor * could[a]
                x["passes"] = all(x[k] for k in res["judged_lines"])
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
    if "refused" in s:
        total = s["valid"] + len(s["void"])
        w.append("runs, valid or void, with an attempt the sandbox refused (flagged, the row is kept): %d of %d" % (sum(len(v) for v in s["refused"].values()), total))
        for a, v in s["refused"].items():
            if v:
                w.append("  %-9s %d runs: %s" % (a, len(v), v))
        for line, n in s["refused_paths"]:
            w.append("  %4d  %s" % (n, line))
        w.append("refusals not flagged, by arm: %s" % s["refused_rest"])
        named = sum(len(v) for v in s["named"].values())
        w.append("runs whose calls name a path outside their directory with no refusal logged: %d of %d%s" % (named, s["valid"], "" if not named else "  <- READ THESE: a loose match, or a hole"))
        for a, v in s["named"].items():
            if v:
                w.append("  %-9s %d runs: %s" % (a, len(v), v))
    else:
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
    if s.get("points"):
        w.append("\npoints, by kind: had of possible")
        for kind, x in s["points"].items():
            w.append("  %-10s " % kind + "  ".join("%s %s/%s" % (a, x["points"][a], x["of"][a]) for a in s["arms"]))
    if s.get("choices"):
        w.append("\nchoices, by task and arm (route@turn):")
        for t, by_arm in s["choices"].items():
            w.append("  %-5s " % t + "  ".join("%s %s" % (a, " ".join("%s:%d" % kv for kv in sorted(c.items()))) for a, c in by_arm.items()))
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
                print(" ", r["arm"], r["task"], r["run"], "missing", r["score"]["missing"], "extra", r["score"]["extra"], "|", (r.get("scored") or r["answer"])[:300])
    if "--json" in argv:
        json.dump({"summary": s, "rows": good}, open(argv[argv.index("--json") + 1], "w"), indent=1, default=str)


if __name__ == "__main__":
    main(sys.argv[1:])
