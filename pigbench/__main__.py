"""python3 -m pigbench <command> ...   Commands: audit, promote, and (the runner's) drive, run, tree."""
import importlib, sys

if len(sys.argv) < 2 or sys.argv[1] not in ("audit", "promote", "drive", "run", "tree"):
    sys.exit(__doc__)
try:
    mod = importlib.import_module("pigbench." + sys.argv[1])
except ImportError as err:
    sys.exit("pigbench %s is not here yet: %s" % (sys.argv[1], err))
sys.exit(mod.main(sys.argv[2:]))
