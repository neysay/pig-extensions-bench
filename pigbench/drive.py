#!/usr/bin/env python3
"""Drive an eval: every arm of every task, interleaved, resumable.

Interleaved means run 1 of every arm on a task before run 2 of any arm, so a
slow drift in the machine or the provider hits the arms together instead of one
arm's block. Resumable means a row already written for a slot is skipped; a void
row is retried, up to the eval's max_void_retries, and the retry is the next row.

An eval with several models is one pass a model, each with its own results
file, run one after the other: a comparison is made inside one model, so the
models are not interleaved, and a local server loads each model once.

Usage: python3 -m pigbench.drive <eval-dir> [--tasks T1,M1] [--runs 5] [--arms base,cm-mixed] [--model M]
"""
import argparse
import datetime
import fcntl
import signal
import time
import hashlib
import json
import os
import shutil
import subprocess
import sys

from pigbench import audit, paths, run as runmod

BENCH = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_FILES = ("models.json", "auth.json", "models-store.json", "settings.json")


def sha256_file(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()[:16]


def snapshot(work, eval_dir):
    """One copy of the agent config and one of the bench, taken before the first slot.

    A pass reads the same files in every slot; a config edited mid-pass, or a
    pigbench edited mid-pass, would otherwise change later rows silently. The
    copy is kept with the pass and the row carries its hashes.
    """
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    agent = os.path.join(os.path.expanduser("~"), ".pig", "agent")
    config = os.path.join(work, "snapshots", "config-" + stamp)
    os.makedirs(config, mode=0o700)
    files = {}
    for name in CONFIG_FILES:
        src = os.path.join(agent, name)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(config, name))
            files[name] = sha256_file(src)
    config_sha = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:16]
    json.dump({"files": files, "sha": config_sha, "from": agent}, open(os.path.join(config, "snapshot.json"), "w"), indent=1)

    bench = os.path.join(work, "snapshots", "bench-" + stamp)
    os.makedirs(bench)
    shutil.copytree(os.path.join(BENCH, "pigbench"), os.path.join(bench, "pigbench"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    # The eval's own files and the trees it names, not baselines, sessions or
    # every tree ever frozen: a nightly copy of those is gigabytes a month.
    spec = json.load(open(os.path.join(eval_dir, "eval.json")))
    tree = spec.get("tree") or {}
    entries = [tree.get("default") or {}] + [v for v in (tree.get("arms") or {}).values() if isinstance(v, dict)]
    wanted = {os.path.basename(e["file"]) for e in entries if isinstance(e, dict) and e.get("file")}
    skip_top = ("sessions", "baselines", "__pycache__")
    def keep(directory, names):
        top = os.path.abspath(directory) == os.path.abspath(eval_dir)
        in_trees = os.path.abspath(directory) == os.path.abspath(os.path.join(eval_dir, "trees"))
        out = []
        for name in names:
            if top and name in skip_top:
                out.append(name)
            elif in_trees and name not in wanted:
                out.append(name)
        return out
    shutil.copytree(eval_dir, os.path.join(bench, "eval"), ignore=keep)
    return config, config_sha, bench


def lock(work, path):
    """One pass at a time per eval. Returns the open lock file, or exits."""
    os.makedirs(work, exist_ok=True)
    f = open(path, "a+")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.seek(0)
        holder = f.read().strip() or "another pass"
        f.close()
        raise SystemExit("a pass is already running on this eval (%s); %s holds the lock" % (path, holder))
    f.seek(0)
    f.truncate()
    f.write("pid %d started %s\n" % (os.getpid(), datetime.datetime.now().isoformat(timespec="seconds")))
    f.flush()
    return f


CURRENT = {"pid": None, "slot": None}


def slot_pid(work, arm, task, n):
    return os.path.join(work, ".slot-%s-%s-%s.pid" % (arm, task, n))


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def clear_slot(work, arm, task, n):
    """Before a slot starts: an orphan from a killed driver is waited for, never raced.

    A SIGKILLed driver cannot clean up, so each slot leaves a pid file. A live
    pid means the previous run of this slot is still going; it may be about to
    write the row, so wait for it. Only a run still alive after its own timeout
    is killed, by its group, because it starts its own session.
    """
    path = slot_pid(work, arm, task, n)
    if not os.path.exists(path):
        return
    try:
        pid = int(open(path).read().split()[0])
    except (ValueError, IndexError):
        os.remove(path)
        return
    if alive(pid):
        wait = int(os.environ.get("PIGBENCH_ORPHAN_WAIT", str(60 * 60 * 3)))
        print("slot %s %s %s: waiting for the run left by a killed driver (pid %d, up to %d s)" % (arm, task, n, pid, wait), flush=True)
        for _ in range(wait):
            if not alive(pid):
                break
            time.sleep(1)
        if alive(pid):
            print("slot %s %s %s: pid %d still alive after %d s, killing its group" % (arm, task, n, pid, wait), flush=True)
            try:
                os.killpg(pid, signal.SIGKILL)
            except OSError:
                pass
            time.sleep(1)
    os.remove(path)


def stop_current(signum, frame):
    """SIGTERM or SIGINT: take the running slot's group with us, then exit."""
    pid = CURRENT.get("pid")
    if pid:
        try:
            os.killpg(pid, signal.SIGTERM)
        except OSError:
            pass
        for _ in range(10):
            if not alive(pid):
                break
            time.sleep(1)
        if alive(pid):
            try:
                os.killpg(pid, signal.SIGKILL)
            except OSError:
                pass
        if CURRENT.get("slot"):
            try:
                os.remove(CURRENT["slot"])
            except OSError:
                pass
    raise SystemExit(130 if signum == signal.SIGINT else 143)


def caffeinate():
    """Keep the machine awake for the pass; nothing to do off macOS."""
    if sys.platform != "darwin" or not shutil.which("caffeinate"):
        return None
    return subprocess.Popen(["caffeinate", "-dimsu", "-w", str(os.getpid())])


def done_rows(path):
    rows = []
    if os.path.exists(path):
        for line in open(path):
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
    return rows


def state(path, arm, task, n):
    """('done'|'void'|'open', attempts) for one slot."""
    rows = [r for r in done_rows(path) if r.get("arm") == arm and r.get("task") == task and r.get("run") == n]
    if any(not r.get("void") for r in rows):
        return "done", len(rows)
    return ("void" if rows else "open"), len(rows)


# The exit status of a pass that stopped itself: see --halt-after.
HALTED = 3


def main(argv):
    p = argparse.ArgumentParser()
    p.add_argument("eval_dir")
    p.add_argument("--tasks", default=None, help="comma-separated task ids, default all")
    p.add_argument("--arms", default=None, help="comma-separated arms, default all")
    p.add_argument("--runs", type=int, default=None)
    p.add_argument("--out", default=None)
    p.add_argument("--dry-run", action="store_true", help="print the plan and stop")
    p.add_argument("--model", default=None, help="one of the eval's models; default every model, one pass each")
    p.add_argument("--halt-after", type=int, default=4,
                   help="stop the pass when this many slots in a row are given up on (0: never). Slots that fail "
                        "one after another mean the bench is broken, not the runs")
    a = p.parse_args(argv)
    ev = audit.load_eval(a.eval_dir, a.model)
    if a.model is None and len(ev["models"]) > 1:
        if a.out:
            raise SystemExit("--out names one results file and this eval has %d models: give --model too" % len(ev["models"]))
        worst = 0
        for model in ev["models"]:
            print("model %s" % model, flush=True)
            worst = max(worst, main(list(argv) + ["--model", model]))
            if worst == HALTED:
                break
        return worst
    # A slot's pid file is named for its arm; with several models the model is
    # part of the name, as it is of the runner's slot directories.
    several = len(ev["models"]) > 1
    tag = lambda arm: "%s-%s" % (audit.model_slug(ev["model"]), arm) if several else arm
    work = runmod.work_dir(ev)
    journal = runmod.journal_dir(ev)
    out = a.out or os.path.join(journal, audit.results_name(ev))
    arms = [x for x in (a.arms.split(",") if a.arms else ev["arms"]) if x]
    for arm in arms:
        if arm not in ev["arms"]:
            raise SystemExit("no arm %r" % arm)
    tasks = [t["id"] for t in ev["task_list"]]
    if a.tasks:
        want = [x.strip() for x in a.tasks.split(",") if x.strip()]
        missing = set(want) - set(tasks)
        if missing:
            raise SystemExit("no such task: %s" % ", ".join(sorted(missing)))
        tasks = want
    runs = a.runs or ev.get("runs", 5)
    retries = ev.get("max_void_retries", 2)
    plan = []
    for task in tasks:
        for n in range(1, runs + 1):
            for arm in arms:
                plan.append((arm, task, n))
    if a.dry_run:
        for arm, task, n in plan:
            print("plan", arm, task, n, state(out, arm, task, n)[0])
        print("%d slots, %d arms, %d tasks, %d runs" % (len(plan), len(arms), len(tasks), runs))
        return 0
    hold = lock(work, os.path.join(work, ".pass.lock"))
    side = out + ".pass.json"
    identity = {"arms": arms, "tasks": tasks, "runs": runs}
    if several:
        identity["model"] = ev["model"]
    if os.path.exists(side):
        kept = json.load(open(side))
        if {k: kept.get(k) for k in identity} != identity:
            raise SystemExit("this results file belongs to a pass of %s; %s asked for %s. A pass under new arms, tasks or runs is a new results file." % (side, side, identity))
        if not (os.path.isdir(kept["config"]) and os.path.isdir(kept["bench"])):
            raise SystemExit("the snapshots named in %s are gone (%s, %s); start a new results file" % (side, kept["config"], kept["bench"]))
        config, bench = kept["config"], kept["bench"]
        print("resuming: config %s  bench %s" % (config, bench), flush=True)
    else:
        config, config_sha, bench = snapshot(journal, os.path.abspath(a.eval_dir))
        json.dump(dict(identity, config=config, bench=bench, started=datetime.datetime.now().isoformat(timespec="seconds")),
                  open(side, "w"), indent=1)
        print("config %s  bench %s" % (config, bench), flush=True)
    env = dict(os.environ)
    env["PIGBENCH_CONFIG"] = config
    env["PIGBENCH_BENCH"] = bench
    env["PIGBENCH_WORK"] = work
    # A slot runs from the bench snapshot, which has no pigbench.json: hand it
    # the data root this driver resolved.
    env["PIGBENCH_DATA"] = paths.data_root()
    env["PYTHONPATH"] = bench + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    keep_awake = caffeinate()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, stop_current)
    if (ev.get("sandbox") or {}).get("pig_state") == "read":
        # PiG's compiled extensions are closed to the pass's runs, so they are
        # compiled now: a pass that starts cold loses every row.
        warm = subprocess.run([sys.executable, "-m", "pigbench.run", os.path.join(bench, "eval"), "--warm", "--model", ev["model"]],
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env)
        print(warm.stdout.strip(), flush=True)
        if warm.returncode != 0:
            print("halt: the arms could not be warmed\n%s" % warm.stderr.strip()[-800:], file=sys.stderr, flush=True)
            if keep_awake:
                keep_awake.terminate()
            hold.close()
            return HALTED
    lost = 0
    for arm, task, n in plan:
        if a.halt_after and lost >= a.halt_after:
            print("halt: %d slots in a row were given up on; the pass stops here and can be resumed" % lost, file=sys.stderr, flush=True)
            if keep_awake:
                keep_awake.terminate()
            hold.close()
            return HALTED
        status, attempts = state(out, arm, task, n)
        if status == "done":
            print("skip %s %s %s" % (arm, task, n), flush=True)
            continue
        tries = 0
        while tries <= retries:
            tries += 1
            clear_slot(work, tag(arm), task, n)
            status, attempts = state(out, arm, task, n)
            if status == "done":
                print("skip %s %s %s (finished while the previous run was waited for)" % (arm, task, n), flush=True)
                break
            print("run %s %s %s attempt %d" % (arm, task, n, tries), flush=True)
            pidfile = slot_pid(work, tag(arm), task, n)
            proc = subprocess.Popen([sys.executable, "-m", "pigbench.run", os.path.join(bench, "eval"),
                                     "--arm", arm, "--task", task, "--run", str(n), "--out", out, "--model", ev["model"]],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
                                    start_new_session=True)
            CURRENT.update(pid=proc.pid, slot=pidfile)
            with open(pidfile, "w") as f:
                f.write("%d %s %s %s %s\n" % (proc.pid, arm, task, n, datetime.datetime.now().isoformat(timespec="seconds")))
            proc.communicate()
            CURRENT.update(pid=None, slot=None)
            try:
                os.remove(pidfile)
            except OSError:
                pass
            if proc.returncode != 0:
                print(proc.stderr.strip()[-800:], flush=True)
            status, attempts = state(out, arm, task, n)
            if status == "done":
                break
        lost = 0 if status == "done" else lost + 1
        if status != "done":
            print("gave up on %s %s %s after %d attempts" % (arm, task, n, tries), file=sys.stderr, flush=True)
    if keep_awake:
        keep_awake.terminate()
    # The next model's pass takes the lock again.
    hold.close()
    rows = done_rows(out)
    missing = []
    for task in tasks:
        for n in range(1, runs + 1):
            for arm in arms:
                if state(out, arm, task, n)[0] != "done":
                    missing.append((arm, task, n, state(out, arm, task, n)[0]))
    voids = {}
    for r in rows:
        if r.get("void"):
            key = "%s/%s" % (r.get("arm"), r.get("task"))
            voids[key] = voids.get(key, 0) + 1
    if not missing:
        auth = os.path.join(config, "auth.json")
        if os.path.exists(auth):
            os.remove(auth)
    print("done: %d rows, %d void, %d slots missing" % (len(rows), sum(voids.values()), len(missing)), flush=True)
    for key in sorted(voids):
        print("  void %-16s %d" % (key, voids[key]), flush=True)
    for arm, task, n, why in missing:
        print("  missing %s %s %s (%s)" % (arm, task, n, why), file=sys.stderr, flush=True)
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
