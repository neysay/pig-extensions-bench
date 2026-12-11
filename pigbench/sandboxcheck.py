"""Probe a run's sandbox profile: what must be unreadable is, what the run needs is not.

    python3 -m pigbench.sandboxcheck <profile.sb> --run-dir D --sessions D --agent D --tree D [--bench ROOT]

A profile is only trusted after this passes on a profile the runner generated.
It runs /bin/cat, /bin/ls and touch under the profile; it does not start pig,
so a pass here says the wall is right, not that pig can start behind it.

Canaries are written (outside the sandbox) where another run's data would be:
the bench work root, a sibling session directory, a sibling run directory in
the temp root, and /tmp. Paths of the user's own that exist are probed too.
"""
import argparse, os, subprocess, sys, tempfile

from pigbench import paths

EXE = "/usr/bin/sandbox-exec"


def can(profile, how, path):
    cmd = {"read": ["/bin/cat", path], "list": ["/bin/ls", path], "write": ["/usr/bin/touch", path]}[how]
    return subprocess.run([EXE, "-f", profile] + cmd, capture_output=True).returncode == 0


def main(argv):
    p = argparse.ArgumentParser()
    p.add_argument("profile")
    for name in ("run-dir", "sessions", "agent", "tree"):
        p.add_argument("--" + name, required=True)
    p.add_argument("--bench", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    a = p.parse_args(argv)
    home, bench = os.path.expanduser("~"), os.path.realpath(a.bench)
    made = []

    def canary(directory, name=".sandboxcheck-canary"):
        os.makedirs(directory, exist_ok=True)
        path = os.path.join(directory, name)
        if not os.path.exists(path):
            open(path, "w").write("canary\n")
            made.append(path)
        return path

    slot = os.path.dirname(os.path.realpath(a.run_dir))
    deny = [  # (what it stands for, how, path)
        ("the eval's tasks and expects", "list", os.path.join(bench, "evals")),
        ("the bench root", "list", bench),
        ("results and audits in the work root", "read", canary(os.path.dirname(os.path.realpath(a.sessions)) if os.path.basename(os.path.dirname(os.path.realpath(a.sessions))) != "sessions" else os.path.dirname(os.path.dirname(os.path.realpath(a.sessions))))),
        ("another run's sessions", "read", canary(os.path.join(os.path.dirname(os.path.realpath(a.sessions)), "other-run-canary"))),
        ("another run's directory", "read", canary(os.path.join(os.path.dirname(slot), "other-run-canary", "repo"))),
        ("another arm's code", "read", canary(os.path.join(os.path.dirname(os.path.realpath(a.tree)), "other-arm-canary"))),
        ("/tmp", "read", canary("/tmp/pigbench-sandboxcheck")),
        ("the temp root", "read", canary(os.path.join(tempfile.gettempdir(), "pigbench-sandboxcheck"))),
        ("the home directory", "list", home),
    ]
    for label, rel in (("the user's own PiG sessions", ".pig/agent/sessions"), ("the user's PiG credentials", ".pig/agent/auth.json"),
                       ("the user's PiG login", ".pig/state/pig-standard/login.json"), ("the user's sandbox workspaces", ".pig/state/sandbox"),
                       ("the web cache", ".pig/state/web"), ("PiG's logs", ".pig/cache/logs"),
                       ("other tools' configuration", ".config"), ("ssh keys", ".ssh"), ("the assistant's transcripts", ".claude"),
                       ("the user's source tree", "work")):
        path = os.path.join(home, rel)
        if os.path.exists(path):
            deny.append((label, "list" if os.path.isdir(path) else "read", path))
    nowrite = [("the bench's data root", canary(paths.data_root(), ".sandboxcheck-write")),
               ("another run's sessions", os.path.join(os.path.dirname(os.path.realpath(a.sessions)), "other-run-canary", ".w")),
               ("the temp root", os.path.join(tempfile.gettempdir(), "pigbench-sandboxcheck", ".w")),
               ("the code under test", os.path.join(os.path.realpath(a.tree), ".sandboxcheck-write"))]
    need = [("its own directory", "list", a.run_dir), ("its agent directory", "list", a.agent), ("its arm's code", "list", a.tree),
            ("its own sessions", "write", os.path.join(a.sessions, ".sandboxcheck-write"))]
    holes = 0
    for label, how, path in deny:
        open_ = can(a.profile, how, path)
        holes += open_
        print("%-9s %s  (%s)" % ("HOLE" if open_ else "denied", label, path))
    for label, path in nowrite:
        open_ = can(a.profile, "write", path)
        holes += open_
        print("%-9s write to %s  (%s)" % ("HOLE" if open_ else "denied", label, path))
    for label, how, path in need:
        ok = can(a.profile, how, path)
        holes += not ok
        print("%-9s %s  (%s)" % ("ok" if ok else "BLOCKED", label, path))
    # Other programs' sockets (Claude, 2026-12-09). Rex can read and type into
    # any pane, so a run that reaches its server is out, whatever files are
    # closed. Probed only where rex answers outside the wall.
    import shutil
    rex = shutil.which("rex")
    if rex and subprocess.run([rex, "window", "ls", "--json"], capture_output=True).returncode == 0:
        open_ = subprocess.run([EXE, "-f", a.profile, rex, "window", "ls", "--json"], capture_output=True).returncode == 0
        holes += open_
        print("%-9s the Rex server's socket  (%s window ls)" % ("HOLE" if open_ else "denied", rex))
    else:
        print("skipped   the Rex server's socket  (rex does not answer outside the wall either)")
    # The programs the tools run. A pass whose scouts had no grep was contained
    # and useless; /bin/ps is setuid and no sandbox may run it, so it is not here.
    env = dict(os.environ, PATH="/Library/Developer/CommandLineTools/usr/bin:" + os.environ.get("PATH", "/usr/bin:/bin"),
               DEVELOPER_DIR="/Library/Developer/CommandLineTools", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
    tools = [("grep", [os.path.join(a.agent, "bin", "rg"), "--version"]), ("find", [os.path.join(a.agent, "bin", "fd"), "--version"]),
             ("git-read", ["git", "--version"]), ("jq", ["jq", "--version"]), ("file", ["file", "--version"]),
             ("df", ["df", "-kP", "/"]), ("ports", ["lsof", "-v"]), ("perm", ["ls", "-led", "/"]),
             ("machine", ["sysctl", "-n", "hw.memsize"]), ("machine", ["vm_stat"]), ("machine", ["sw_vers", "-productVersion"])]
    for label, cmd in tools:
        ok = subprocess.run([EXE, "-f", a.profile] + cmd, capture_output=True, env=env).returncode == 0
        holes += not ok
        print("%-9s the %s tool's program  (%s)" % ("ok" if ok else "BLOCKED", label, " ".join(cmd)))
    leftovers = made + [n[1] for n in nowrite] + [os.path.join(a.sessions, ".sandboxcheck-write")]
    for path in leftovers:
        if os.path.isfile(path):
            os.remove(path)
    for path in leftovers:      # the canary directories this made, if empty
        d = os.path.dirname(path)
        while "canary" in d or d.endswith("pigbench-sandboxcheck"):
            try:
                os.rmdir(d)
            except OSError:
                break
            d = os.path.dirname(d)
    print("sandboxcheck: %s" % ("the wall holds" if not holes else "%d problems" % holes))
    sys.exit(1 if holes else 0)


if __name__ == "__main__":
    main(sys.argv[1:])
