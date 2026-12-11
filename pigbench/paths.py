"""Where the bench keeps what it produces: outside the code.

The repository holds code, eval definitions and the small text records of
decisions (criteria, audits, reads, baselines, the promotions ledger). What a
pass produces lives under a data root, per eval:

    <data>/<eval>/journal/   kept: results files and their pass records, logs,
                             sessions/ (what an audit recounts from), trees/
                             (the frozen code under test), snapshots/ (the
                             config and bench a pass ran from)
    <data>/<eval>/scratch/   rebuilt on demand, safe to delete between passes:
                             agents/, trees/ (thawed), corpus/, profiles/, the
                             pass lock and slot pid files

The data root is, in order: the environment variable PIGBENCH_DATA; "data" in
pigbench.json at the bench root; ~/.pigbench/data.

    python3 -m pigbench.paths [<eval>]      print the directories
"""
import json, os, sys

BENCH = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT = os.path.join("~", ".pigbench", "data")
CONFIG = "pigbench.json"


def data_root():
    chosen = os.environ.get("PIGBENCH_DATA")
    if not chosen:
        path = os.path.join(BENCH, CONFIG)
        if os.path.exists(path):
            chosen = (json.load(open(path)) or {}).get("data")
    chosen = os.path.expanduser(chosen or DEFAULT)
    if not os.path.isabs(chosen):
        # A relative "data" in pigbench.json is relative to the bench, not to
        # the directory the command happens to be run from.
        chosen = os.path.join(BENCH, chosen)
    root = os.path.abspath(chosen)
    if root == BENCH or root.startswith(BENCH + os.sep):
        raise SystemExit("the data root %s is inside the bench %s; data is kept outside the code" % (root, BENCH))
    return root


def journal(name):
    return os.path.join(data_root(), name, "journal")


def scratch(name):
    return os.path.join(data_root(), name, "scratch")


def main(argv):
    print("data", data_root())
    for name in argv:
        print("journal", journal(name))
        print("scratch", scratch(name))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
