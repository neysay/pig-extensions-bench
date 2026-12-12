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
import datetime
import hashlib
import signal
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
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
    directory of its own under the system temp dir. An eval's "run_root" names
    another: the system one is /private/var/folders/<two characters>/<thirty>/T,
    and a model asked to hand its working directory to a subagent miscopied
    it, which the outside-path rule then voided (2026-12-11). It must not be
    under the bench or its data root.
    """
    root = os.environ.get("PIGBENCH_RUN_ROOT") or (os.path.join(os.path.expanduser(ev["run_root"]), ev["name"]) if ev.get("run_root") else os.path.join(
        os.path.normpath(os.environ.get("TMPDIR", "/tmp")), "pigbench-runs", ev["name"]))
    os.makedirs(root, exist_ok=True)
    return root


def run_dir_for(ev, arm, task_id, n):
    """A run's working directory: <run root>/<name>/repo.

    The name is the slot's, which says the arm, the task and the run. PiG puts
    the working directory in the system prompt, so an eval whose arm names
    would tell the subject something says "run_dir": "random", and the name is
    eight random hex characters, new for every run. The row records it.
    """
    name = secrets.token_hex(4) if ev.get("run_dir") == "random" else audit.slot_name(ev, arm, task_id, n)
    return os.path.join(run_root(ev), name, "repo")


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


def parent_session(session_dir, since=None):
    """The parent's own session file of this run: the newest one written since it started.

    No slack on the time: a retry starts within a second of the attempt before
    it, and with slack the watcher read that attempt's session, saw a finished
    opening and stopped the retry at once (2026-12-11). The file is made after
    the run starts, on the same clock.
    """
    found = []
    for name in os.listdir(session_dir) if os.path.isdir(session_dir) else []:
        path = os.path.join(session_dir, name)
        if name.endswith(".jsonl") and (since is None or os.path.getmtime(path) >= since):
            found.append(path)
    return max(found, key=os.path.getmtime) if found else ""


def stop_early(ev, proc, session_dir, since, done):
    """Stop a run once its parent has done what the eval measures.

    stop "first_call": the first assistant message is in the session file.
    stop "decision": the parent's opening has ended (session.decision): it
    called a tool the eval names in stop_on, answered, or used up its window.
    Letting the chosen tool run is minutes of a subagent nobody scores, and for
    a web tool it is a request nobody asked to send. The whole group is
    stopped, as a timeout does. `done` is set when this did the stopping, so
    the exit status it causes is not read as a failure.
    """
    while proc.poll() is None:
        path = parent_session(session_dir, since)
        try:
            if not path:
                acted = False
            elif ev["stop"] == "decision":
                acted = audit.opening(ev, path) is not None
            else:
                acted = session.first_action(path) is not None
        except OSError:
            acted = False
        if acted:
            done.set()
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(proc.pid, sig)
                except OSError:
                    return
                for _ in range(20):
                    if proc.poll() is not None:
                        return
                    time.sleep(0.1)
            return
        time.sleep(0.2)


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


# What a run may read of the system when the eval says sandbox.reads "closed":
# named, not everything the CLOSED list leaves out. /opt, /Applications, the
# rest of /Library and of /private/etc and /private/var are then shut. The
# /private/etc and /private/var entries are the files a shell and the C library
# open on their own account.
SYSTEM_CLOSED = ["/usr", "/System", "/bin", "/sbin", "/dev", "/Library/Developer/CommandLineTools",
                 "/private/var/db/timezone", "/private/etc/localtime", "/private/var/db/dyld",
                 "/private/var/select"]
# PATH for such a run: the system's own directories. The user's PATH names
# directories the wall shuts, and a shell that looks a command up in them is
# refused once per directory, which would be logged as the run's attempt.
PATH_CLOSED = "/Library/Developer/CommandLineTools/usr/bin:/usr/bin:/bin:/usr/sbin:/sbin"


def reads_closed(ev):
    return (ev.get("sandbox") or {}).get("reads") == "closed"


by_log = audit.by_log


def _q(path):
    return '"' + path.replace("\\", "\\\\").replace('"', '\\"') + '"'


def pig_usage_stamps(ev, home=None):
    """Patterns for the one file a run may still write under PiG's compiled
    extensions when sandbox.pig_state is "read": each cell's usage.json.

    PiG rewrites that last-used stamp when it is an hour old, and a cell whose
    stamp it cannot write it tries to compile again, which the wall refuses:
    the first pass with the state closed lost every run from its sixty-first
    minute on (2026-12-11). The stamp holds a time and nothing else; the cell's
    runner and its ready.json stay read-only. The second pattern is the
    temporary file PiG writes the stamp through, `.usage-<random>`; no other
    file can be made in a cell.
    """
    if (ev.get("sandbox") or {}).get("pig_state") != "read":
        return []
    cells = os.path.realpath(os.path.join(home or os.path.expanduser("~"), ".pig", "cache", "cells"))
    if not re.match(r"^[A-Za-z0-9_./-]+$", cells):
        raise SystemExit("pig_state read: cannot write a pattern for %r" % cells)
    cells = cells.replace(".", "[.]")
    return ["^%s/[a-z]+/[0-9a-f]+/usage[.]json$" % cells, "^%s/[a-z]+/[0-9a-f]+/[.]usage-[A-Za-z0-9]+$" % cells]


def sandbox_profile(box, read, write, network="localhost", sockets=(), write_regex=(), closed=False, tag=None):
    """A sandbox-exec profile for one run: closed by root, opened by path.

    Read: the run's own directory, its slot (sessions and temp), its agent
    directory, its tree, the pig binary, the one provider settings file, and
    the system paths a binary needs. Write: the run's directory, its slot and
    its agent directory. Nothing else under the user's home, nothing under the
    bench, nothing in /tmp.
    """
    # tag: every refusal this profile makes carries it in the kernel's log, so
    # a run's refusals are found by its own tag and no other process's are.
    said = ' (with message %s)' % _q(tag) if tag else ""
    head = SANDBOX_HEAD.replace("(deny default)", "(deny default%s)" % said)
    if closed:
        # Nothing is readable but what is listed below. The root directory
        # itself is: a program reads it as it starts.
        lines = [head, '(allow file-read* (literal "/"))']
    else:
        lines = [head, "(allow file-read*)"]
        for root in CLOSED:
            lines.append('(deny file-read* (subpath %s)%s)' % (_q(root), said))
    lines.append("(allow file-read*")
    for path in list(read) + list(write):
        lines.append("  (subpath %s)" % _q(os.path.realpath(path)))
    lines.append(")")
    seen = []
    for path in list(read) + list(write) + (SYSTEM_CLOSED if closed else SYSTEM):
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
    for pattern in write_regex:
        lines.append("  (regex #%s)" % _q(pattern))
    lines.append(")")
    if network == "localhost" or network.startswith("localhost:"):
        # "localhost" is every loopback port; "localhost:8787,8000" is those
        # ports and no other, for a run whose subject has a shell: a search
        # front end or any other local service is then out of its reach.
        ports = network.split(":", 1)[1].split(",") if ":" in network else ["*"]
        for port in ports:
            if port != "*" and not port.strip().isdigit():
                raise SystemExit("sandbox network %r: a port is a number" % network)
            lines.append('(allow network-outbound (remote ip "localhost:%s"))' % port.strip())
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

    read += SYSTEM_CLOSED if reads_closed(ev) else SYSTEM
    # A scratch directory, for an eval whose subject can write: the one place
    # outside its working directory a run is told it may use.
    scratch = audit.scratch_dir(run_dir) if ev.get("scratch") else None
    if scratch:
        os.makedirs(scratch, exist_ok=True)
        read.append(scratch)
    # PiG's own harness socket directory, one per user: /tmp/pig-<uid>. It is a
    # named path, not /tmp, and it holds sockets only.
    for pigtmp in ("/tmp/pig-%d" % os.getuid(), "/private/tmp/pig-%d" % os.getuid()):
        read.append(pigtmp)
    write = [run_dir, slot, agent] + ([scratch] if scratch else [])
    for pigtmp in ("/tmp/pig-%d" % os.getuid(), "/private/tmp/pig-%d" % os.getuid()):
        write.append(pigtmp)
    # PiG compiles an extension the first time it loads it, into the user's own
    # PiG cache, so these are writable by default. That is safe only for a
    # subject that cannot write. An eval whose subject has a shell says
    # sandbox.pig_state "read": the staged SDK, the compiled extensions and the
    # toolchains are then read-only, and only PiG's lock files stay writable.
    # The caches must be warm, which one earlier run of each arm makes them.
    closed = (ev.get("sandbox") or {}).get("pig_state") == "read"
    names = ("cache/.gc.lock", "cache/.auto-gc.lock", "cache/.last-auto-gc", "cache/cells/go/.locks") if closed else (
        "state/pigsdk", "cache/cells", "cache/ext", "cache/toolchains", "cache/.gc.lock", "cache/.auto-gc.lock", "cache/.last-auto-gc", "toolchains")
    for name in names:
        path = os.path.join(home, ".pig", name)
        if os.path.exists(path):
            write.append(path)
    cache = os.path.join(home, "Library", "Caches", "go-build")
    if os.path.exists(cache) and not closed:
        write.append(cache)
    return read, write


def sandbox_wrap(ev, run_dir, work, agent, slot, tree_dir, profile_path=None, tag=None):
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
                           sockets=[os.path.join(slot, "tmp")], write_regex=pig_usage_stamps(ev),
                           closed=reads_closed(ev), tag=tag)
    path = profile_path or os.path.join(work, "profiles", "%s.sb" % os.path.basename(slot))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
    return [exe, "-f", path]


LOG = "/usr/bin/log"
DENIED = re.compile(r"^Sandbox: (.+?)\((\d+)\) deny\(\d+\) (\S+) ?(.*)$")


def refusal_kind(op):
    """What a refused operation was after: "content" (reading a file or a
    directory, writing, the network), "metadata" (asking whether a path exists
    and how big it is), or "other" (a system query that names no file).

    Only content is an attempt to get at something. A program that lists the
    machine's open files asks after every one of them: one lsof was 1,400
    metadata refusals (2026-12-12), and none of them was a read.
    """
    if op == "file-read-metadata":
        return "metadata"
    if op.startswith("file-") or op.startswith("network"):
        return "content"
    return "other"


def sandbox_refusals(ev, profile, tag, started, sentinel, acted=None, until=None, wait=30):
    """What the sandbox refused one run, read from the kernel's log:
    (flagged records, counts of the rest, error).

    The signal is the kernel's own record of each refusal, not the words of a
    tool result. Every refusal a tagged profile makes is logged with the tag
    (sandbox_profile), so the records of this run are the ones that carry its
    tag. The log is written a moment behind, so one more refusal is made here,
    on a file kept for the purpose, and the log is read until that one shows:
    what came before it is then in. It also shows the wall was up, with this
    profile, on this run. If it never shows, the error says so and the row is
    void: a run whose refusals cannot be read has not been checked.

    A flagged record is {"op", "path", "process", "n"}, one per operation and
    path; the kernel folds repeats together, so n is a floor. A refusal is
    flagged when it is the subject's own attempt at something. The rest are
    counted by why they are not:

      startup   before `acted`, when the subject's first message was written:
                PiG and its extensions starting, which the subject had no part
                in. With no such moment, every refusal is startup.
      after     from `until` on, when the opening ended at a call the eval
                stops on: the tool it chose starting up before the run is
                stopped. Nothing after the decision is scored either.
      metadata, other   see refusal_kind.
      ignored   named by the eval's contained.ignore, patterns matched
                against "process operation path": what a program does on its
                own account whatever it was asked.
    """
    rest = {"startup": 0, "after": 0, "metadata": 0, "other": 0, "ignored": 0}
    if not os.path.exists(LOG):
        return [], rest, "%s is not on this machine" % LOG
    subprocess.run(["/usr/bin/sandbox-exec", "-f", profile, "/bin/cat", sentinel], capture_output=True)
    start = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(started - 2))
    query = [LOG, "show", "--start", start, "--style", "ndjson", "--predicate",
             'sender == "Sandbox" AND eventMessage CONTAINS "%s"' % tag]
    ignore = (ev.get("contained") or {}).get("ignore") or []
    deadline = time.time() + wait
    while True:
        try:
            got = subprocess.run(query, capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            return [], rest, "reading the sandbox log timed out"
        if got.returncode != 0:
            return [], rest, "the sandbox log could not be read: %s" % (got.stderr or "").strip()[:200]
        found, seen, others = {}, False, {k: set() for k in rest}
        for line in got.stdout.splitlines():
            try:
                entry = json.loads(line)
                message = entry.get("eventMessage") or ""
                at = datetime.datetime.strptime(entry.get("timestamp") or "", "%Y-%m-%d %H:%M:%S.%f%z").timestamp()
            except Exception:
                continue
            m = DENIED.match(message.split("\n", 1)[0])
            if not m:
                continue
            process, _, op, path = m.groups()
            if path == sentinel:
                seen = True
            elif acted is None or at < acted:
                others["startup"].add((op, path))
            elif until is not None and at >= until:
                others["after"].add((op, path))
            elif refusal_kind(op) != "content":
                others[refusal_kind(op)].add((op, path))
            elif any(re.search(pattern, "%s %s %s" % (process, op, path)) for pattern in ignore):
                others["ignored"].add((op, path))
            else:
                rec = found.setdefault((op, path), {"op": op, "path": path, "process": process, "n": 0})
                rec["n"] += 1
        rest = {k: len(v) for k, v in others.items()}
        flagged = sorted(found.values(), key=lambda r: (r["op"], r["path"]))
        if seen:
            return flagged, rest, None
        if time.time() > deadline:
            return flagged, rest, "the sandbox log did not show the run's own test refusal within %d s" % wait
        time.sleep(1)


def run(ev, arm, task, n, out):
    work = work_dir(ev)
    os.makedirs(work, exist_ok=True)
    sha = arm_tree(ev, work, arm)
    agent = agent_dir(ev, work, arm)
    commit = corpus(ev, work)
    run_dir = run_dir_for(ev, arm, task["id"], n)
    slot = os.path.dirname(run_dir)
    if os.path.isdir(slot):
        shutil.rmtree(slot)
    os.makedirs(slot)
    shutil.copytree(os.path.join(work, "corpus"), run_dir, symlinks=True)
    slot = os.path.join(journal_dir(ev), "sessions", audit.slot_name(ev, arm, task["id"], n))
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
    tag = "pigbench-" + secrets.token_hex(8) if by_log(ev) else None
    if tag and not (ev.get("sandbox") or {}).get("profile"):
        raise SystemExit("eval.json: contained.by sandbox_log needs sandbox.profile")
    command = sandbox_wrap(ev, run_dir, work, agent, slot, os.path.join(work, "trees", arm), tag=tag) + [
        PIG, "-p", prompt, "--agent-dir", agent, "--approve", "--no-skills",
        "--no-context-files", "--model", ev["model"], "--tools", ",".join(ev.get("tools") or [tool]),
        "--session-dir", sessions]
    if ev.get("scratch"):
        # Said in the system prompt, the same words for every arm: a run that
        # is not told where it may write finds /tmp by habit and is void for it.
        line = ev["scratch"] if isinstance(ev["scratch"], str) else audit.SCRATCH_LINE
        command += ["--append-system-prompt", line.format(path=audit.scratch_dir(run_dir))]
    env = dict(os.environ)
    # The real git, not /usr/bin/git, which is the xcrun shim and wants a cache
    # it cannot write inside the wall.
    env["PATH"] = PATH_CLOSED if reads_closed(ev) else "/Library/Developer/CommandLineTools/usr/bin:" + env.get("PATH", "/usr/bin:/bin")
    env["DEVELOPER_DIR"] = "/Library/Developer/CommandLineTools"
    # git reads the user's ~/.gitconfig, which is closed; the tools need no
    # config of the user's to read a repository.
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.update(resolve_provider_keys(agent))
    env["TMPDIR"] = tmp
    # The shell's own record of where it is belongs to whoever started the
    # bench: pig looks at $PWD, which was the bench's directory (seen in the
    # sandbox log as a refusal on every run, 2026-12-12).
    env["PWD"] = run_dir
    env.pop("OLDPWD", None)
    # A timeout must not leave the child running: the child is its own session,
    # so the whole group is killed, sandbox-exec and the pig under it.
    timeout = ev.get("timeout", 1800)
    timed_out = False
    # stdin is closed to pig: it reads a piped stdin as part of the prompt and
    # waits for it to end, so a run started from a shell whose stdin is a pipe
    # that never closes sat until its timeout with no session (2026-12-11).
    proc = subprocess.Popen(command, cwd=run_dir, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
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
    stopped = threading.Event()
    if ev["stop"] != "end":
        threading.Thread(target=stop_early, args=(ev, proc, sessions, started, stopped), daemon=True).start()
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
    # A run this file stopped on purpose did not fail: its exit status is ours.
    proc = subprocess.CompletedProcess(command, 0 if stopped.is_set() and not timed_out else proc.returncode, stdout, stderr)
    seconds = round(time.time() - started, 1)
    if ev["subject"] == "parent":
        details, report = None, ""
    else:
        details, report = parent_scout(sessions, tool, since=started)
    rec = {"eval": ev["name"], "arm": arm, "task": task["id"], "run": n,
           "seconds": seconds, "exit": proc.returncode, "tree": sha, "corpus": commit,
           "tasks_sha": ev.get("tasks_sha"), "scorer": ev.get("scorer"), "scorer_sha": ev.get("scorer_sha"),
           "model": ev["model"], "pig": pig_version(), "answer_tail": proc.stdout[-1500:], "run_dir": os.path.basename(os.path.dirname(run_dir)),
           "config_sha": config_snapshot()[1], "bench_sha": bench_sha(),
           "eval_sha": _sha_files([os.path.join(ev["dir"], n) for n in ("eval.json", ev["tasks"])])}
    if proc.returncode != 0:
        # A pig that fails to start or dies leaves no session; keep why.
        rec["stderr_tail"] = (stderr or "")[-1200:]
    rec.update(parent_tokens(sessions, since=started))
    rec["sessionFile"] = ""
    s = None
    path = ""
    if stopped.is_set():
        rec["stopped"] = ev["stop"]
    if ev["subject"] == "parent":
        # The session that was asked is the one measured: no tool result is
        # followed to a child, and a parent that called nothing still has a row.
        rec["subject"] = "parent"
        path = parent_session(sessions, since=started)
        if path and session.first_action(path) is not None:
            rec["sessionFile"] = path
            s = session.read(path)
            rec["status"] = "ok"
            rec["subject_turns"] = s["turns"]
            rec["subject_calls"] = s["calls"]
            rec["subject_tokens"] = s["tokens"]
            rec["prompt_tokens"] = s["first"]
            rec["subject_tools"] = [t.get("name") for t in s["system"]["tools"]]
            outside = session.outside_calls(path, audit.fair_paths(ev, path))
            rec["outside_calls"] = outside[:40]
            rec["outside_count"] = len(outside)
        else:
            rec["void"] = "the parent session has no assistant message"
    elif details:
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
    if tag:
        # Refused attempts are flagged and the row is kept: the wall refused
        # them, so the run saw nothing it should not have. A path a call names
        # is still recorded (outside_calls) for the audit to set beside the
        # log, and voids nothing.
        sentinel = os.path.join(os.path.realpath(work), "sentinel")
        if not os.path.exists(sentinel):
            open(sentinel, "w").write("a run's sandbox must refuse to read this\n")
        times = session.assistant_times(path) if path else []
        found = audit.opening(ev, path) if path and ev["stop"] == "decision" else None
        refused, rest, problem = sandbox_refusals(
            ev, command[2], tag, started, sentinel, acted=times[0] if times else None,
            until=times[found["turn"] - 1] if found and found["end"] == "call" else None)
        rec["refused"] = refused[:60]
        rec["refused_count"] = len(refused)
        rec["refused_rest"] = rest
        if problem and "void" not in rec:
            rec["void"] = problem
    elif "void" not in rec and rec.get("outside_calls"):
        # A refused step out and a successful one both void the row: the rule is
        # about the attempt. Name the refused case differently so a refusal is
        # not read as contamination, but only when every outside call was
        # refused (a refusal cannot be mapped back to a call).
        refused = session.wall_refusals(path) if path else []
        if refused and len(refused) >= len(rec["outside_calls"]):
            rec["void"] = "refused outside the run directory: %s" % (rec["outside_calls"][:3],)
            rec["wall_refusals"] = refused[:10]
        else:
            rec["void"] = "the %s called outside its run directory: %s" % (ev["subject"], rec["outside_calls"][:3],)
    if "void" not in rec:
        reasons = audit.void_reasons(ev, arm, s, rec.get("status"))
        if reasons:
            rec["void"] = "; ".join(reasons)
    if ev["subject"] == "parent" and s:
        rec["scored"] = audit.scored_text(ev, task, s, "", path)
        try:
            rec["facts"] = ev["score"](rec["scored"], task)
        except Exception as err:
            rec["facts_error"] = str(err)
    elif details:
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
    p.add_argument("--arm", default="-")
    p.add_argument("--task", default="-")
    p.add_argument("--run", type=int, default=0)
    p.add_argument("--out", default=None)
    p.add_argument("--model", default=None, help="one of the eval's models; default its \"model\", else the first")
    p.add_argument("--check", action="store_true", help="load the eval and its trees, run nothing")
    p.add_argument("--warm", action="store_true",
                   help="for an eval with sandbox.pig_state read: run one row of each arm with PiG's state writable, so its "
                        "extensions are compiled before the pass closes it. The rows go to the work directory, not the results")
    p.add_argument("--write-profile", action="store_true",
                   help="write the sandbox profile for a slot and print its path, run nothing")
    p.add_argument("--paths", action="store_true",
                   help="with --write-profile: print the profile, run directory, sessions directory, agent directory, tree, network, scratch directory, pig_state, reads and log tag, one a line")
    a = p.parse_args(argv)
    ev = audit.load_eval(a.eval_dir, a.model)
    ev.setdefault("tasks_sha", None)
    if a.write_profile:
        work = work_dir(ev)
        arm = a.arm if a.arm in ev["arms"] else sorted(ev["arms"])[0]
        slot = os.path.join(journal_dir(ev), "sessions", audit.slot_name(ev, arm, a.task, a.run))
        run_dir = run_dir_for(ev, arm, a.task, a.run)
        os.makedirs(os.path.join(slot, "sessions"), exist_ok=True)
        os.makedirs(run_dir, exist_ok=True)
        path = os.path.join(work, "profiles", "%s.sb" % os.path.basename(slot))
        agent = agent_dir(ev, work, arm)
        tag = "pigbench-check-" + secrets.token_hex(8) if by_log(ev) else ""
        sandbox_wrap(ev, run_dir, work, agent, slot, os.path.join(work, "trees", arm), path, tag=tag or None)
        print(path)
        if a.paths:
            for other in (run_dir, slot, agent, os.path.join(work, "trees", arm), (ev.get("sandbox") or {}).get("network", "localhost"),
                          audit.scratch_dir(run_dir) if ev.get("scratch") else "", (ev.get("sandbox") or {}).get("pig_state", "write"),
                          (ev.get("sandbox") or {}).get("reads", "open"), tag):
                print(other)
        return 0
    if a.warm:
        # The one place PiG's state is opened to a run, and never by the eval's
        # own settings: a pass does this first, on the first task, and keeps
        # no row of it.
        ev["sandbox"] = dict(ev.get("sandbox") or {}, pig_state="write")
        out = os.path.join(work_dir(ev), "warm.jsonl")
        cold = 0
        for arm in ev["arms"]:
            rec = run(ev, arm, ev["task_list"][0], 0, out)
            print("warm %s: %s" % (arm, rec.get("void") or "ok"), flush=True)
            cold += bool(rec.get("void"))
        return 1 if cold else 0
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
    out = a.out or os.path.join(journal_dir(ev), audit.results_name(ev))
    print(json.dumps(run(ev, a.arm, task, a.run, out)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
