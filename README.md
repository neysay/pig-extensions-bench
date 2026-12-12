# pig-extensions-bench

Evals of the PiG harness and its extensions: does a change make the agent
cheaper, slower, or wrong? Each eval compares arms (a control and one or more
variants) on fixed tasks, with pass lines written before the numbers.

Python 3.9 or later, standard library only. Written against 3.9.6
(`/usr/bin/python3`). `./check.sh` must pass after any change here.

## Layout

    pigbench/            the core; knows nothing about any one eval
      run.py drive.py tree.py   the runner: one run, the loop over arms x tasks x runs, the frozen code under test
      session.py         reads a PiG session file: turns, calls, tokens, scripts, cap cuts, refusal notes
      audit.py           recounts a results file from the session files and applies the eval's lines
      scorers/           one file per scorer version; a scorer that has scored a pass is never edited
      promote.py         the gate an arm passes to become the default, the promotions ledger, baselines, regress
      selftest.py promotetest.py   run by check.sh
    evals/<name>/        one eval: data and rules, no harness code
      eval.json          arms (settings overlays), controls, code under test, void rules, scorer, pass lines
      tasks.json         prompts and expected answers
      fixtures.py        scorer cases from this eval's real answers
      expect/            a second, independent computation of the expected answers
      baselines/         the text record: CRITERIA.md (the criteria as frozen, with dated changes), each pass's
                         audit and reads, stored baselines; promotions.jsonl sits beside eval.json
    pigbench.json        where the data root is, unless PIGBENCH_DATA says otherwise

## Code here, data elsewhere

Nothing a pass produces is kept in this repository. `pigbench/paths.py` resolves
a data root: the environment variable `PIGBENCH_DATA`, else `"data"` in
`pigbench.json`, else `~/.pigbench/data`. Under it, per eval:

    <data>/<eval>/journal/   kept. Results files and their pass records, logs, sessions/ (an audit
                             recounts from these), trees/ (the frozen code under test, named by
                             eval.json), snapshots/ (the config and bench each pass ran from)
    <data>/<eval>/scratch/   rebuilt on demand; delete it whenever no pass is running. Agent
                             directories, thawed trees, the corpus export, sandbox profiles, the lock

A run's working copy of the corpus is made under the system temp directory and
removed when the run's row is written (`PIGBENCH_KEEP_RUNS=1` keeps it).
`python3 -m pigbench.paths codemode` prints the three directories.

## Run

    python3 -m pigbench drive evals/codemode --tasks T1,T2,T3
    python3 -m pigbench audit evals/codemode ~/.pigbench/data/codemode/journal/results.jsonl --wrong

    python3 -m pigbench drive evals/routing                    # one pass a model, one after the other
    python3 -m pigbench drive evals/routing --model omlx/Inkling-2-Mini-oQ4e-mtp
    python3 -m pigbench audit evals/routing ~/.pigbench/data/routing/journal/results-Inkling-2-Mini-oQ4e-mtp.jsonl --wrong

## What a run measures

Every count, void rule and score is taken from one session file, the run's
subject. Four fields of `eval.json` say what that is and how the run is made.
Each has a default, and the defaults are the bench as it was when `codemode`
was its only eval, so an eval that names none of them runs as it always did.

| Field | Default | Other value |
|---|---|---|
| `subject` | `"child"`: the session the eval's `tool` spawned, found through the parent's tool result | `"parent"`: the session that was asked. No child is needed, and a parent that calls nothing still has a row. |
| `tools` | the one name in `tool` | a list: every tool the parent is offered |
| `stop` | `"end"`: the run finishes | `"first_call"`: the run is stopped when the parent's first assistant message is in its session file. `"decision"`: it is stopped when the parent's opening ends, which is its first `window` turns, or sooner if it calls a tool named in `stop_on` or answers. |
| `models` | the one name in `model` | a list. Each model is its own pass with its own results file (`results-<model>.jsonl`) and its own slot directories; an arm is compared with base inside one model, and `promote` refuses a file that mixes two. |

`scored` takes two more values beside `answer` and `report`. `first_call` is
the subject's first action written as `tool key=value; tool`, with the
arguments `scored_args` names. `decision` is where its opening ended:
`turn=2 end=call; scout breadth=medium`.

A scorer may return `points` beside `ok`: a share of 1 for each run. The audit
then prints points per kind and offers two more lines to `judged`: `points`
(no fewer than base, less the gap between the controls) and `floor` (at least
`lines.points_floor_share` of the points there were to have). `task_defaults`
in `eval.json` is merged into every task, for what a scorer needs and every
task shares.

`scratch: true` gives every run a scratch directory beside its working
directory, opens it in the wall, tells the run where it is in one line appended
to the system prompt (the same line for every arm), and does not void a row for
naming it. An eval whose subject can write should set it: a run that is not
told where it may write finds `/tmp` by habit.

`run_dir: "random"` names a run's working directory with random characters
instead of its arm, task and run: PiG puts the working directory in the system
prompt, and an arm's name should not be a hint. `run_root` puts those
directories somewhere with a short plain path instead of the system temp
directory, whose path a model miscopies. `sandbox.pig_state: "read"`
closes PiG's shared state (compiled extensions, the staged SDK, toolchains, the
Go build cache) to writing, for a subject with a shell; it needs those caches
warm, which one earlier run of each arm makes them. One file stays writable,
each compiled extension's `usage.json`: PiG rewrites that last-used stamp when
it is an hour old and will not load an extension whose stamp it cannot write.

`drive` warms such an eval before its first slot (`run --warm`): one row of
each arm with PiG's state writable, kept out of the results, so the extensions
are compiled before the pass closes them.

`sandbox.reads: "closed"` turns the read side of the wall round. By default a
run can read anything outside a list of closed roots (`/Users`, `/tmp`, the
temp root, ...), which leaves `/opt`, `/Applications` and `/etc` open by
omission. Closed, a run can read its own directories and the system
directories `run.SYSTEM_CLOSED` names, and nothing else. Its `PATH` is the
system's own directories.

`contained.by: "sandbox_log"` changes how a run is held to its directory. The
default (rule 8 below) searches the text of each tool call for a path outside
the run's directory and voids the row. That reads words, not what happened: a
sentence that ends in a path with a full stop was void, and so was a refused
read that saw nothing. With `sandbox_log` the wall is what contains a run, and
what it refused is read from the kernel's own log of sandbox refusals. Each
run's profile tags its refusals, so a run's records are found by its tag.
A refusal is flagged when it is the subject's own attempt to read, write or
reach the network during its opening; the row is kept and scored, since the
run saw nothing. Refusals before the subject's first message (PiG starting),
after the decision (the chosen tool starting), of a stat, or named by
`contained.ignore` are counted and not flagged. A run whose log cannot be read
is void. `audit` prints the flagged runs and paths per arm, and, as a check
from the other side, the runs whose calls name an outside path with no refusal
logged: each of those is one to read. It needs an account that can read the
system log (an admin account can) and `sandbox.profile`.

`drive` stops a pass when four slots in a row are given up on (`--halt-after`):
slots failing one after another mean the bench is broken, not the runs.

`sandbox.network` is `"localhost"` (every loopback port) or
`"localhost:8787"` (the ports named and no other). An eval whose subject has a
shell names its ports. `./check.sh` probes every eval's profile, and the probe
includes the internet: it must be closed.

| Eval | Subject | Scored on | Models |
|---|---|---|---|
| `codemode` | the scout child | its answer or report | one |
| `routing` | the parent | where its opening ended | two |

## Rules that keep a delta meaning "the harness changed"

1. Two control arms, always. They run the same thing; their difference is the
   noise. An effect counts only beyond it, and a task is judged on accuracy
   only when the controls agree on it.
2. The code under test is a frozen copy with a hash in every row. Never the
   working tree.
3. Criteria, tasks and scorer are fixed and checksummed before the first row.
   A change after that is a dated line and a new pass.
4. The audit recounts from session files. Session files are kept beside the
   results; without them a pass cannot be audited again.
5. Every answer a scorer marks wrong is read by a person or a second model,
   plus a sample marked right. The read is the verified score. A scorer error
   found that way becomes a fixture and a new scorer version; the old one stays.
6. Expected answers are computed twice, by scripts that share no code
   (`expect/`), and the prompt is read against the expect by someone who did
   not write it. Arm 2's T1 expected a function that was not on the path.
7. A prompt must not fight the agent's own brief. Arm 2 asked for "paths and
   nothing else" from a scout whose brief says to lead with evidence; the
   scorer then failed correct answers.

8. A run must stay in its own directory. The agent under test is read-only but
   not confined: pass 2 had scouts find other runs' copies of the corpus, past
   answers and tasks.json itself. Work directories live outside the bench, and
   a run that makes a call outside its own (bar the allowed SDK paths) is void.
   `audit` prints the count; it must be 0.

## Adding an eval

Make `evals/<name>/` with an `eval.json` and `tasks.json` (copy codemode's for
an eval of what a child does, routing's for an eval of what the parent chooses,
and change the arms, void rules and lines), write fixtures from a pilot's real
answers, and run `./check.sh`, which checks every eval under `evals/`. If the core needs to know your eval's name, the
eval.json is missing a field.

## Known limits

- `score_v3` judges prose by cue words and was fitted on arm 3's 75 answers.
  The next task file should ask for the answer in a fixed form so the scorer
  reads only that, and M2 and M3 should say whether the defining file counts.
- The trace order test accepts any later mention of each name, so a report
  that lists the right functions in the wrong order can pass (pass 2, cm-mixed
  T3 run 2). Every trace answer is read until the answer form is fixed.
- Five runs a cell rules out a large defect, not a one-in-ten failure.
