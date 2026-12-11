# Pass 8 audit: the baseline of the promoted base (2026-12-10)

Tree arm10-5d2c0e96f9f5 (mixed is the default). Arms base and base2, no
settings, the same configuration. 6 tasks x 12 runs. Started 11:01:40, ended
14:02. Nothing is judged (CRITERIA section 20): the pass measures the gap
between two identical controls.

Recount from session files (`python3 -m pigbench.audit`): 144 valid, 1 void,
one tree, no slot missing or twice, no row mismatch, no arm breach, no call
outside a run directory among valid rows, no tool broken by the environment.
First request 4,630 to 4,666 tokens in both arms.

Void: base2 T3 run 6. A script ran `find` with `path: ".."` twice (for
`go.work*` and the SDK's sources); both returned "No files found". Rerun.

## Totals (72 runs an arm)

| | base | base2 | gap |
|---|---|---|---|
| trace tokens | 5,222,665 | 5,197,236 | 25,429 (0.5%) |
| mechanical tokens | 3,279,878 | 3,182,947 | 96,931 (3.0%) |
| all tokens | 8,502,543 | 8,380,183 | 122,360 (1.4%) |
| turns | 607 | 576 | 31 |
| wall clock, minutes | 90.9 | 87.4 | 3.5 |
| scorer correct | 70 | 68 | |
| verified correct | 71 | 72 | |

Pass 7's cm-mixed, the same configuration on tree arm 9 at 12 runs: 8,424,694
tokens, 587 turns, 88.2 minutes, 71 verified. It sits between the two controls.

At 5 runs (pass 6) two identical controls differed 21.5% on trace tokens. At 12
runs they differ 0.5%.

## The six scorer fails, each read (`pass8-reads.json`)

- base2 T2 runs 1, 5, 6, 11: correct. The known ordering false fail: the answer
  names the writer first or gives the path back to front.
- base M1 run 6: correct. The five with right counts, plus two labelled "next
  closest". The limit note fired on the first grep and the scout recounted per file.
- base M1 run 7: **wrong**, cause read as model. A grep of the `subagent`
  directory alone passes the tool's 50KB limit. The limit note fired on five
  scripts. The scout took `subagent` out of its directory list, tried
  `read_files` (cut at 400 lines, noted), and answered a top five with no
  `subagent` file in it. The harness said each time that the data was partial;
  the model reported it as complete. The note's advice "redo narrower (one path
  or one file)" was enough in run 6 and not in run 7. The 50KB limit is the
  obstacle underneath, and a counting search would remove it.

Scorer: 5 of 6 fails false (4 the T2 ordering case, 1 the "next closest" case).

## Scripts

base: 266 scripts in 48 of 72 runs, 16 failed, 28 cut at the output cap.
base2: 263 in 52, 7 failed, 30 cut; two scripts had calls refused at the
per-script ceiling (M1 run 6: 285 calls refused; M2 run 5: 613).

## Baseline

`python3 -m pigbench.promote baseline evals/codemode --results
work/codemode/results-pass8.jsonl --reads evals/codemode/baselines/pass8-reads.json`
accepts the pass. Not stored yet: `--record` waits for the grade of this audit.
