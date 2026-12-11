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

Make `evals/<name>/` with an `eval.json` and `tasks.json` (copy codemode's and
change the arms, void rules and lines), write fixtures from a pilot's real
answers, and run `./check.sh`. If the core needs to know your eval's name, the
eval.json is missing a field.

## Known limits

- `score_v3` judges prose by cue words and was fitted on arm 3's 75 answers.
  The next task file should ask for the answer in a fixed form so the scorer
  reads only that, and M2 and M3 should say whether the defining file counts.
- The trace order test accepts any later mention of each name, so a report
  that lists the right functions in the wrong order can pass (pass 2, cm-mixed
  T3 run 2). Every trace answer is read until the answer form is fixed.
- Five runs a cell rules out a large defect, not a one-in-ten failure.
