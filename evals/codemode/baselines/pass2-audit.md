# Pass 2 audit (Claude, 2026-12-09): T1-T3 on the fixed tree. NOT A CLEAN PASS.

`python3 -m pigbench audit evals/codemode work/codemode/results-pass2.jsonl`
Tree b5261d55c8d9, tasks 7cc67a0ab047fe93, scorer score_v3 68072af3bbb5f916.
75 valid, 0 void, every slot once, row turns and tokens equal the recount, no arm breach.

## The finding that decides the pass: runs were not contained

20 of 75 runs made tool calls outside their own work directory (not counting
the SDK and the module cache, which T3 fairly sends a scout to):

| | base | base2 | cm-on | cm-mixed | cm-only |
|---|---|---|---|---|---|
| runs that left their directory | 5 | 4 | 7 | 3 | 1 |

The work directories are inside the bench (`work/codemode/runs/<arm>-<task>-<n>`),
so a scout that searches one level up finds 45 other copies of the corpus, and
at the bench root it finds `evals/codemode/`: tasks.json with the expects, the
baselines' results with past answers, and 349 past sessions.

Three runs were shown that material:
- base T3 run 3 grepped `evals/codemode/tasks.json` (the result shows the three `"expect": [` blocks), listed baselines/, and read `expect/main.go`.
- base T3 run 1 got grep hits inside `baselines/child-sessions/*.jsonl` (a past run's work on the same question).
- cm-on T1 run 5 got a grep hit in `baselines/results-codemode.jsonl`: a past T1 answer.

The rest spent calls and tokens on the bench root, the other run directories,
`~/work/src` and `~`. That lands unevenly on the arms (9 control runs, 1
cm-only run), so the token and turn comparison is biased too.

Not new, only worse: arm 2 had 12 of 150 (all T3, one or two calls each, in
/tmp/bench). Arm 3 (M1-M3) had 0 of 75, so pass 1 stands.

Mine as much as the runner's: I put the baselines, with their answers, in the
same tree as the work directories.

## Numbers, for the record only

| | base | base2 | cm-on | cm-mixed | cm-only |
|---|---|---|---|---|---|
| tokens, sum of task medians | 726,833 | 808,640 | 702,963 (97%) | 464,430 (64%) | 543,506 (75%) |
| turns | 31 | 35 | 32 | 31 | 32 |
| correct, scorer (whole report) | 15 | 15 | 15 | 15 | 15 |
| correct, verified by reading | 15 | 15 | 15 | **14** | 15 |

Per task tokens: T1 149,896 / 111,089 / 148,014 / 104,012 / 98,939. T2 120,892 /
99,850 / 169,195 / 60,829 / 83,431. T3 456,045 / 597,701 / 385,754 / 299,589 /
361,136. Control gap 81,807 tokens, 4 turns. On 13a's lines all three modes pass.

## Scorer check (section 12 step 1)

I read all 75 answers against the paths, which I checked in the corpus:
T1 reportExecute (child.go:393) -> write (child.go:441, report.go:498) -> markdown -> writeFileAtomic;
T2 finishRun (runs.go:274) -> readTree (286) -> writeTree (287);
T3 execute (agent.go:52) -> runForeground (128, 135) -> runner.Spawn (138) -> realSpawn -> ... -> Prompt.

- False fails: 0.
- **False passes: 1.** cm-mixed T3 run 2 gives execute -> Spawn -> realSpawn ->
  runForeground: every function and file is right and the order is wrong
  (runForeground calls Spawn, agent.go:138). The order test passes it because
  it accepts any later mention of each name, and a long report mentions them
  all again.
- Cause of that answer, from its session: it read all of subagent/agent.go and
  its own grep printed `agent.go:138: c, err := s.runner.Spawn(ctx, run)`. No
  script was cut, no call refused, it did not leave its directory. It had the
  evidence and wrote the order wrong: the model, not the harness.

So verified: cm-mixed 14 of 15, the others 15 of 15. By section 12's first
trigger (fewer verified-correct than base in total) cm-mixed is one short on
this pass. Its cause is not fixable from an extension, which is the stop rule;
but the pass is not clean, so nothing is concluded from it.

## What has to change before the rerun

1. Runner: work directories outside the bench and outside any directory that
   holds another run, e.g. a fresh temporary root per run, the corpus alone in it.
2. Runner: a void rule from `session.outside_calls(path, allow)` (new, in
   pigbench/session.py; eval.json `contained.allow` lists the SDK and module
   cache). A run that leaves its directory is void and its slot is rerun. This
   cannot stop a scout searching `~`; it makes sure such a run is never scored.
3. Audit: prints the count per arm (done). check.sh passes.
4. Scorer: the trace order test needs the fixed answer form too; until then
   every trace answer is read. Known limit, added to the README.
