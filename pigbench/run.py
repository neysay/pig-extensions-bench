#!/usr/bin/env python3
"""One run of one eval: one arm, one task, one repetition. Writes one row.

The eval's eval.json says everything that differs between evals: the tool and
breadth to call, the arms as settings overlays, the tree the code under test is
frozen from, the corpus the child reads, the prompt, and the void rules. This
file knows about arms, agent directories, sessions and rows; it knows nothing
about codemode or subagents.

The row carries what the audit reads (arm, task, run, status, void, sessionFile,
seconds, tree, details.answer) and what a rescore years later needs (eval, the
tasks and scorer checksums, the model, the parent's context).

Usage: python3 -m pigbench.run <eval-dir> --arm base --task M1 --run 1 [--out FILE]
"""
import argparse
import hashlib
import signal
import json
import os
import shutil
import subprocess
import sys
import time

from pigbench import audit, paths, session, tree

HOME = os.path.expanduser("~/.pig/agent")

# The prompt every arm gets: one call of the eval's tool, the task verbatim, and
# one neutral line, so an arm's numbers are not the parent's phrasing. An eval
# can replace it with "prompt".
DEFAULT_PROMPT = ("Call the {tool} tool once with breadth {breadth} and exactly this task, "
                  "then print its report verbatim:\n\n{task}\n\n{neutral}")
CONFIG_FILES = ("models.json", "auth.json", "models-store.json", "settings.json")


def work_dir(ev):
    """Where a pass keeps what it can rebuild: agent directories, thawed trees,
    the corpus export, sandbox profiles, the lock. The eval's scratch directory
    under the data root (paths.py), outside the code.

    PIGBENCH_WORK overrides it; the driver passes its own to every slot.
    """
    if os.environ.get("PIGBENCH_WORK"):
        return os.path.abspath(os.environ["PIGBENCH_WORK"])
    return paths.scratch(ev["name"])


def journal_dir(ev):
    """Where a pass keeps what must last: results, sessions, frozen trees,
    snapshots, logs. The eval's journal directory under the data root."""
    return paths.journal(ev["name"])


def trees_home(ev, spec):
    """The directory a tree spec's file is relative to: the journal, where
    frozen trees live, or the eval directory for an eval that still ships one."""
    if os.path.exists(os.path.join(journal_dir(ev), spec["file"])):
        return journal_dir(ev)
    return ev["dir"]


def _sha_files(paths):
    h = hashlib.sha256()
    for p in sorted(paths):
        h.update(os.path.basename(p).encode())
        h.update(open(p, "rb").read())
    return h.hexdigest()[:16]


def bench_sha():
    """The code that ran the slot: the snapshot's pigbench, or the live one."""
    root = os.environ.get("PIGBENCH_BENCH")
    pkg = os.path.join(root, "pigbench") if root else os.path.dirname(os.path.abspath(__file__))
    return _sha_files([os.path.join(pkg, f) for f in os.listdir(pkg) if f.endswith(".py")])


def config_snapshot():
    """The agent config the slot was given: (dir, sha). PIGBENCH_CONFIG names a pass's copy."""
    root = os.environ.get("PIGBENCH_CONFIG")
    if root:
        snap = os.path.join(root, "snapshot.json")
        sha = json.load(open(snap))["sha"] if os.path.exists(snap) else None
        return root, sha
    files = {}
    for name in CONFIG_FILES:
        p = os.path.join(HOME, name)
        if os.path.exists(p):
            files[name] = _sha_files([p])
    return HOME, hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:16]


def run_root(ev):
    """Where a run's working directory lives.

    Not under the bench: a child that walks up from its cwd must find other
    runs' copies of the same corpus and nothing else, never the eval's tasks,
    expects or baselines. PIGBENCH_RUN_ROOT moves it; the default is a
    directory of its own under the system temp dir.
    """
    root = os.environ.get("PIGBENCH_RUN_ROOT") or os.path.join(
        os.path.normpath(os.environ.get("TMPDIR", "/tmp")), "pigbench-runs", ev["name"])
    os.makedirs(root, exist_ok=True)
    return root


def dig(settings, dotted, value):
    """Set (or with value None delete) a dotted key, creating maps on the way."""
    parts = dotted.split(".")
    for part in parts[:-1]:
        nxt = settings.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            settings[part] = nxt
        settings = nxt
    if value is None:
        settings.pop(parts[-1], None)
    else:
        settings[parts[-1]] = value


def load_commented_json(path):
    """A JSON file that may carry whole-line `//` comments, as PiG allows in
    models.json. Only a line that is nothing but a comment is dropped: a `//`
    later in a line is left alone, since every URL holds one.
    """
    with open(path) as f:
        lines = [line for line in f if not line.lstrip().startswith("//")]
    return json.loads("".join(lines))


def resolve_provider_keys(agent):
    """Run each provider's `!command` key outside the sandbox and pass the value
    in the environment, so no run needs to read the file the key lives in.

    models.json in the agent directory is rewritten to "$PIGBENCH_<NAME>_KEY".
    Returns the environment additions.
    """
    path = os.path.join(agent, "models.json")
    if not os.path.exists(path):
        return {}
    try:
        models = load_commented_json(path)
    except Exception:
        return {}
    env = {}
    changed = False
    for name, provider in (models.get("providers") or {}).items():
        key = provider.get("apiKey") or ""
        if not key.startswith("!"):
            continue
        out = subprocess.run(key[1:], shell=True, capture_output=True, text=True, timeout=60)
        if out.returncode != 0 or not out.stdout.strip():
            continue
        var = "PIGBENCH_%s_KEY" % name.upper().replace("-", "_")
        env[var] = out.stdout.strip()
        provider["apiKey"] = "$" + var
        changed = True
    if changed:
        json.dump(models, open(path, "w"), indent=1)
    return env


def agent_dir(ev, work, arm):
    """A fresh agent directory: the user's settings with the eval's overlay and
    the arm's, the eval's packages resolved inside the arm's tree."""
    path = os.path.join(work, "agents", arm)
    if os.path.isdir(path):
        shutil.rmtree(path)
    os.makedirs(path)
    config_root = config_snapshot()[0]
    for name in CONFIG_FILES:
        src = os.path.join(config_root, name)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(path, name))
    settings_path = os.path.join(path, "settings.json")
    settings = json.load(open(settings_path)) if os.path.exists(settings_path) else {}
    for key, value in (ev.get("settings") or {}).items():
        dig(settings, key, value)
    for key, value in (ev["arms"][arm].get("settings") or {}).items():
        dig(settings, key, value)
    settings.setdefault("subagents", {})
    settings["subagents"]["panes"] = "off"
    settings["packages"] = [os.path.join(work, "trees", arm, p) for p in ev.get("packages", [])]
    # The tools a scout searches with are PiG's own copies in the user's agent
    # directory, which the sandbox closes: copy rg and fd beside the arm's own
    # agent files so grep and find work inside the wall.
    tools = os.path.join(path, "bin")
    os.makedirs(tools, exist_ok=True)
    for name in ("rg", "fd"):
        src = os.path.join(HOME, "bin", name)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(tools, name))
    json.dump(settings, open(settings_path, "w"), indent=1)
    ext = os.path.join(path, "extensions")
    os.makedirs(ext)
    for name in ev.get("linked_extensions", []):
        target = os.path.join(work, "trees", arm, name)
        if os.path.isdir(target):
            os.symlink(target, os.path.join(ext, name))
    return path


def arm_tree(ev, work, arm):
    """The code under test for this arm: a frozen tarball, or a directory."""
    spec = dict(ev["tree"].get("default") or {})
    spec.update(ev["tree"].get(arm) or {})
    into = os.path.join(work, "trees", arm)
    if spec.get("dir"):
        src = os.path.expanduser(spec["dir"])
        if os.path.isdir(into):
            shutil.rmtree(into)
        shutil.copytree(src, into, symlinks=True)
        return tree.hash_tree(into)
    if not spec.get("file"):
        raise SystemExit("eval.json tree: no file and no dir for arm %r" % arm)
    manifest = tree.thaw(trees_home(ev, spec), spec, into)
    return manifest["sha"]


def corpus(ev, work):
    """The repository the child reads, exported once per work directory."""
    into = os.path.join(work, "corpus")
    spec = ev.get("corpus") or {}
    stamp = os.path.join(work, "corpus.commit")
    want = spec.get("commit", "HEAD")
    if os.path.isdir(into) and os.path.exists(stamp) and open(stamp).read().strip() == want:
        return want
    got = tree.export_corpus(os.path.expanduser(spec["repo"]), want, into)
    open(stamp, "w").write(got)
    return got


def parent_scout(session_dir, tool, since=None):
    """The scout tool result's details and text from the parent session.

    A slot is reused by a rerun, and the sessions of earlier runs stay in it, so
    only files written since this run started are read: a failed run must not
    be scored from the run before it.
    """
    found = []
    for root, _, files in os.walk(session_dir):
        for name in files:
            if not name.endswith(".jsonl"):
                continue
            path = os.path.join(root, name)
            if since is not None and os.path.getmtime(path) < since - 5:
                continue
            found.append(path)
    if not found:
        return None, ""
    path = max(found, key=os.path.getmtime)
    for line in open(path, errors="ignore"):
        try:
            msg = json.loads(line).get("message", {})
        except Exception:
            continue
        if msg.get("role") != "toolResult" or msg.get("toolName") != tool:
            continue
        text = "".join(b.get("text", "") for b in (msg.get("content") or []) if isinstance(b, dict))
        return msg.get("details") or {}, text
    return None, ""


def parent_tokens(session_dir, since=None):
    """The parent's own context: the first and last prompt it sent, and the delta."""
    first = last = None
    for root, _, files in os.walk(session_dir):
        for name in files:
            if not name.endswith(".jsonl"):
                continue
            path = os.path.join(root, name)
            if since is not None and os.path.getmtime(path) < since - 5:
                continue
            for line in open(path, errors="ignore"):
                try:
                    msg = json.loads(line).get("message", {})
                except Exception:
                    continue
                if msg.get("role") != "assistant":
                    continue
                use = msg.get("usage") or {}
                if use.get("input") is None:
                    continue
                total = use["input"] + (use.get("cacheRead") or 0)
                if first is None:
                    first = total
                last = total
    return {"parent_first_tokens": first, "parent_last_tokens": last,
            "parent_context_delta": (last - first) if first is not None and last is not None else None}


SANDBOX_HEAD = """(version 1)
(deny default)
(allow process-exec)
(allow process-fork)
(allow process-info* (target same-sandbox))
(allow signal (target same-sandbox))
(allow mach-lookup)
(allow ipc-posix-shm)
(allow ipc-posix-sem)
(allow sysctl-read)
"""

# Closed by root, not by home directory: a home-only deny leaves /tmp, the
# temp root and every sibling run open, which is what pass 2 leaked through.
CLOSED = ["/Users", "/Volumes", "/private/tmp", "/tmp", "/private/var/folders",
          "/var/folders", "/private/var/db/dslocal", "/Library/Keychains"]
SYSTEM = ["/usr", "/System", "/Library", "/private/etc", "/dev", "/bin", "/sbin",
          "/private/var/db/timezone", "/private/etc/localtime"]


def _q(path):
    return '"' + path.replace("\\", "\\\\").replace('"', '\\"') + '"'


def sandbox_profile(box, read, write, network="localhost", sockets=()):
    """A sandbox-exec profile for one run: closed by root, opened by path.

    Read: the run's own directory, its slot (sessions and temp), its agent
    directory, its tree, the pig binary, the one provider settings file, and
    the system paths a binary needs. Write: the run's directory, its slot and
    its agent directory. Nothing else under the user's home, nothing under the
    bench, nothing in /tmp.
    """
    lines = [SANDBOX_HEAD, "(allow file-read*)"]
    for root in CLOSED:
        lines.append('(deny file-read* (subpath %s))' % _q(root))
    lines.append("(allow file-read*")
    for path in list(read) + list(write):
        lines.append("  (subpath %s)" % _q(os.path.realpath(path)))
    lines.append(")")
    seen = []
    for path in list(read) + list(write) + SYSTEM:
        d = os.path.dirname(os.path.realpath(path))
        while d not in ("/", "") and d not in seen:
            seen.append(d)
            d = os.path.dirname(d)
    lines.append("(allow file-read-metadata")
    for d in sorted(set(seen) | {"/tmp", "/private/tmp", "/var", "/private/var"}):
        lines.append("  (literal %s)" % _q(d))
    lines.append(")")
    lines.append("(allow file-write*")
    for path in write:
        lines.append("  (subpath %s)" % _q(os.path.realpath(path)))
    lines.append('  (literal "/dev/null") (literal "/dev/stdout") (literal "/dev/stderr") (literal "/dev/tty")')
    lines.append(")")
    if network == "localhost":
        lines.append('(allow network-outbound (remote ip "localhost:*"))')
        # Unix sockets only where the harness listens: the sockets under
        # /tmp/pig-<uid>. A blanket rule reaches every socket the user can,
        # Rex's included.
        pig_sock = "/private/tmp/pig-%d" % os.getuid()
        for sock in [pig_sock] + [os.path.realpath(s) for s in sockets]:
            lines.append('(allow network-outbound (remote unix-socket (subpath %s)))' % _q(sock))
            lines.append('(allow network-bind (local unix-socket (subpath %s)))' % _q(sock))
    elif network == "all":
        lines.append("(allow network*)")
    return "\n".join(lines) + "\n"


def sandbox_paths(ev, run_dir, work, agent, slot, tree_dir):
    """What one run may read and write, and the env that keeps it home.

    Nothing under ~/.omlx is open: a provider's key command is run outside the
    sandbox and the value passed in the environment (resolve_provider_keys).
    The pig binary is allowed by directory because it is one program.
    """
    home = os.path.expanduser("~")
    read = [run_dir, slot, agent, os.path.join(home, ".local", "bin")]
    if tree_dir:
        read.append(tree_dir)
    # PiG's own state: the extension SDK is staged and locked here, and the
    # docs section of the system prompt is read from it. Nothing else under
    # ~/.pig is open, and the agent directory is the copy in the bench.
    # The cells compile at load; the module and build caches are code, not
    # answers. A warm cell cache makes them unnecessary and they close then.
    for path in (os.path.join(home, "go", "pkg", "mod"),
                 os.path.join(home, "Library", "Caches", "go-build")):
        if os.path.exists(path):
            read.append(path)
    # Named parts only (Claude, 2026-12-09): state/ also holds the user's PiG
    # login, sandbox workspaces and a web cache, and cache/ holds logs.
    for name in ("state/pigsdk", "cache/cells", "cache/ext", "cache/toolchains", "cache/.gc.lock", "cache/.auto-gc.lock", "cache/.last-auto-gc", "docs", "toolchains"):
        path = os.path.join(home, ".pig", name)
        if os.path.exists(path):
            read.append(path)
    # The extensions are Go cells the SDK compiles when a child loads: the
    # toolchain, the module cache and the build cache are code, not answers.

    read += SYSTEM
    # PiG's own harness socket directory, one per user: /tmp/pig-<uid>. It is a
    # named path, not /tmp, and it holds sockets only.
    for pigtmp in ("/tmp/pig-%d" % os.getuid(), "/private/tmp/pig-%d" % os.getuid()):
        read.append(pigtmp)
    write = [run_dir, slot, agent]
    for pigtmp in ("/tmp/pig-%d" % os.getuid(), "/private/tmp/pig-%d" % os.getuid()):
        write.append(pigtmp)
    for name in ("state/pigsdk", "cache/cells", "cache/ext", "cache/toolchains", "cache/.gc.lock", "cache/.auto-gc.lock", "cache/.last-auto-gc", "toolchains"):
        path = os.path.join(home, ".pig", name)
        if os.path.exists(path):
            write.append(path)
    cache = os.path.join(home, "Library", "Caches", "go-build")
    if os.path.exists(cache):
        write.append(cache)
    return read, write


def sandbox_wrap(ev, run_dir, work, agent, slot, tree_dir, profile_path=None):
    """The command prefix that confines one run, or [] when the eval asks for none."""
    if not (ev.get("sandbox") or {}).get("profile"):
        return []
    exe = "/usr/bin/sandbox-exec"
    if not os.path.exists(exe):
        raise SystemExit("sandbox: sandbox-exec is not on this machine")
    read, write = sandbox_paths(ev, run_dir, work, agent, slot, tree_dir)
    # The harness binds its own socket under TMPDIR, which is the slot's tmp:
    # a unix socket needs network-bind on the path, file-write does not cover it.
    text = sandbox_profile(run_dir, read, write, (ev.get("sandbox") or {}).get("network", "localhost"),
                           sockets=[os.path.join(slot, "tmp")])
    path = profile_path or os.path.join(work, "profiles", "%s.sb" % os.path.basename(slot))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
    return [exe, "-f", path]


def run(ev, arm, task, n, out):
    work = work_dir(ev)
    os.makedirs(work, exist_ok=True)
    sha = arm_tree(ev, work, arm)
    agent = agent_dir(ev, work, arm)
    commit = corpus(ev, work)
    run_dir = os.path.join(run_root(ev), "%s-%s-%s" % (arm, task["id"], n), "repo")
    slot = os.path.dirname(run_dir)
    if os.path.isdir(slot):
        shutil.rmtree(slot)
    os.makedirs(slot)
    shutil.copytree(os.path.join(work, "corpus"), run_dir, symlinks=True)
    slot = os.path.join(journal_dir(ev), "sessions", "%s-%s-%s" % (arm, task["id"], n))
    sessions = os.path.join(slot, "sessions")
    os.makedirs(sessions, exist_ok=True)
    tmp = os.path.join(slot, "tmp")
    os.makedirs(tmp, exist_ok=True)
    os.environ["TMPDIR"] = tmp
    tool = ev.get("tool", "scout")
    prompt = ev.get("prompt", DEFAULT_PROMPT).format(tool=tool, breadth=ev.get("breadth", "medium"),
                                 task=task["prompt"], neutral=ev.get("neutral_line", ""))
    if ev.get("guard_line"):
        prompt = prompt + "\n\n" + ev["guard_line"]
    started = time.time()
    command = sandbox_wrap(ev, run_dir, work, agent, slot, os.path.join(work, "trees", arm)) + [
        PIG, "-p", prompt, "--agent-dir", agent, "--approve", "--no-skills",
        "--no-context-files", "--model", ev["model"], "--tools", tool,
        "--session-dir", sessions]
    env = dict(os.environ)
    # The real git, not /usr/bin/git, which is the xcrun shim and wants a cache
    # it cannot write inside the wall.
    env["PATH"] = "/Library/Developer/CommandLineTools/usr/bin:" + env.get("PATH", "/usr/bin:/bin")
    env["DEVELOPER_DIR"] = "/Library/Developer/CommandLineTools"
    # git reads the user's ~/.gitconfig, which is closed; the tools need no
    # config of the user's to read a repository.
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.update(resolve_provider_keys(agent))
    env["TMPDIR"] = tmp
    # A timeout must not leave the child running: the child is its own session,
    # so the whole group is killed, sandbox-exec and the pig under it.
    timeout = ev.get("timeout", 1800)
    timed_out = False
    proc = subprocess.Popen(command, cwd=run_dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, env=env, start_new_session=True)

    def pass_on(signum, frame):
        """The driver was told to stop: take the pig down with us, it is our session."""
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except OSError:
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
        raise SystemExit(143 if signum == signal.SIGTERM else 130)

    previous = {sig: signal.signal(sig, pass_on) for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()
        stdout, stderr = proc.communicate()
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    proc = subprocess.CompletedProcess(command, proc.returncode, stdout, stderr)
    seconds = round(time.time() - started, 1)
    details, report = parent_scout(sessions, tool, since=started)
    rec = {"eval": ev["name"], "arm": arm, "task": task["id"], "run": n,
           "seconds": seconds, "exit": proc.returncode, "tree": sha, "corpus": commit,
           "tasks_sha": ev.get("tasks_sha"), "scorer": ev.get("scorer"), "scorer_sha": ev.get("scorer_sha"),
           "model": ev["model"], "pig": pig_version(), "answer_tail": proc.stdout[-1500:],
           "config_sha": config_snapshot()[1], "bench_sha": bench_sha(),
           "eval_sha": _sha_files([os.path.join(ev["dir"], n) for n in ("eval.json", ev["tasks"])])}
    if proc.returncode != 0:
        # A pig that fails to start or dies leaves no session; keep why.
        rec["stderr_tail"] = (stderr or "")[-1200:]
    rec.update(parent_tokens(sessions, since=started))
    rec["sessionFile"] = ""
    s = None
    if details:
        rec["details"] = details
        rec["status"] = details.get("status") or details.get("outcome")
        path = details.get("sessionFile") or ""
        if path and os.path.exists(path):
            rec["sessionFile"] = path
            s = session.read(path)
            rec["child_turns"] = s["turns"]
            rec["child_calls"] = s["calls"]
            rec["child_tokens"] = s["tokens"]
            rec["prompt_tokens"] = s["first"]
            rec["child_tools"] = [t.get("name") for t in s["system"]["tools"]]
            # What the child answered on, read from its session. "model" above
            # is the parent's --model; an unpinned child runs on the host default.
            rec["child_model"] = ", ".join(sorted(s.get("models") or {})) or None
            rec["scripts"] = len(s["scripts"])
            rec["cut_scripts"] = sum(1 for q in s["scripts"] if q["cut"])
            rec["refused_calls"] = sum(q["refused"] for q in s["scripts"])
            outside = session.outside_calls(path, (ev.get("contained") or {}).get("allow") or [])
            rec["outside_calls"] = outside[:40]
            rec["outside_count"] = len(outside)
        else:
            rec["void"] = "no child session file"
    else:
        rec["void"] = "no scout result in the parent session"
    if timed_out:
        rec["void"] = "timed out after %d s" % timeout
    elif proc.returncode != 0 and "void" not in rec:
        rec["void"] = "pig exited %d" % proc.returncode
    if "void" not in rec and rec.get("outside_calls"):
        # A refused step out and a successful one both void the row: the rule is
        # about the attempt. Name the refused case differently so a refusal is
        # not read as contamination, but only when every outside call was
        # refused (a refusal cannot be mapped back to a call).
        refused = session.wall_refusals(path) if path else []
        if refused and len(refused) >= len(rec["outside_calls"]):
            rec["void"] = "refused outside the run directory: %s" % (rec["outside_calls"][:3],)
            rec["wall_refusals"] = refused[:10]
        else:
            rec["void"] = "the child called outside its run directory: %s" % (rec["outside_calls"][:3],)
    if "void" not in rec:
        reasons = audit.void_reasons(ev, arm, s, rec.get("status"))
        if reasons:
            rec["void"] = "; ".join(reasons)
    if details:
        scored = details.get("answer") or ""
        if (task.get("scored") or ev["scored"].get(task.get("kind", ""))) == "report" and s:
            scored = s["report"]
        try:
            rec["facts"] = ev["score"](scored, task)
        except Exception as err:
            rec["facts_error"] = str(err)
    write_row(out, rec)
    # The run's working copy of the corpus is scratch: the audit recounts from
    # the session files. Left in place it is tens of megabytes a run.
    if not os.environ.get("PIGBENCH_KEEP_RUNS"):
        shutil.rmtree(os.path.dirname(run_dir), ignore_errors=True)
    return rec


# The pig binary by absolute path: a cron or launchd job's PATH need not have
# ~/.local/bin, and sandbox-exec execvp()s the name it is given.
PIG = shutil.which("pig") or os.path.expanduser("~/.local/bin/pig")


def pig_version():
    try:
        out = subprocess.run([PIG, "--version"], capture_output=True, text=True, timeout=20).stdout.strip()
        return out.splitlines()[0] if out else None
    except Exception:
        return None


def results_path(out):
    """The results file a row may be written to, or exit.

    On 2026-12-10 a variable holding pig's output shadowed the results path, and
    rows were written to directories named after scout answers. A results file
    is one line of path ending in .jsonl; anything else is refused before a
    directory is made for it.
    """
    out = str(out)
    name = os.path.basename(out)
    if not name.endswith(".jsonl") or "\n" in out or len(out) > 1024 or len(name) > 200:
        raise SystemExit("refusing to write a result row to %r: a results file is a path ending in .jsonl" % out[:120])
    return os.path.abspath(out)


def write_row(out, rec):
    out = results_path(out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "a") as fh:
        fh.write(json.dumps(rec) + "\n")


def main(argv):
    p = argparse.ArgumentParser()
    p.add_argument("eval_dir")
    p.add_argument("--arm", required=True)
    p.add_argument("--task", required=True)
    p.add_argument("--run", type=int, required=True)
    p.add_argument("--out", default=None)
    p.add_argument("--check", action="store_true", help="load the eval and its trees, run nothing")
    p.add_argument("--write-profile", action="store_true",
                   help="write the sandbox profile for a slot and print its path, run nothing")
    a = p.parse_args(argv)
    ev = audit.load_eval(a.eval_dir)
    ev.setdefault("tasks_sha", None)
    if a.write_profile:
        work = work_dir(ev)
        arm = a.arm if a.arm in ev["arms"] else sorted(ev["arms"])[0]
        slot = os.path.join(journal_dir(ev), "sessions", "%s-%s-%s" % (arm, a.task, a.run))
        run_dir = os.path.join(run_root(ev), "%s-%s-%s" % (arm, a.task, a.run), "repo")
        os.makedirs(os.path.join(slot, "sessions"), exist_ok=True)
        os.makedirs(run_dir, exist_ok=True)
        path = os.path.join(work, "profiles", "%s.sb" % os.path.basename(slot))
        sandbox_wrap(ev, run_dir, work, agent_dir(ev, work, arm), slot, os.path.join(work, "trees", arm), path)
        print(path)
        return 0
    if a.check:
        work = work_dir(ev)
        for arm in ev["arms"]:
            print(arm, arm_tree(ev, work, arm))
        print("ok: %d arms, %d tasks" % (len(ev["arms"]), len(ev["task_list"])))
        return 0
    if a.arm not in ev["arms"]:
        raise SystemExit("no arm %r; arms are %s" % (a.arm, ", ".join(sorted(ev["arms"]))))
    task = next((t for t in ev["task_list"] if t["id"] == a.task), None)
    if task is None:
        raise SystemExit("no task %r" % a.task)
    out = a.out or os.path.join(journal_dir(ev), "results.jsonl")
    print(json.dumps(run(ev, a.arm, task, a.run, out)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
