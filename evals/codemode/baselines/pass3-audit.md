# Pass 3 audit (Claude, 2026-12-09)

File: work/codemode/results-pass3.jsonl, started 14:36:32, ended about 16:19.
Trace tasks T1-T3, 5 arms, 5 runs, under the sandbox. Tree b5261d55c8d9 in all
75 rows, tasks 7cc67a0ab047fe93, scorer score_v4 a5d1d536bcc5d0d1.

## Integrity
- 76 rows, 75 valid, no slot missing or twice, no row mismatch, no arm breach.
- Outside calls in valid rows: 0 of 75. Tools broken by the environment: 0 of 75.
- One void, retried: cm-mixed T3 4. Its scripts read
  ~/.pig/state/pigsdk/sdk-56ac48cd44612ed3, the path in the corpus's go.mod
  replace lines. The wall leaves that folder open (pig needs it); it holds SDK
  source, no eval data. The void rule caught it. One void in one arm does not
  change a line.
- Two earlier attempts are records only: results-pass3-stopped.jsonl (6 rows,
  stopped for the narrowing) and results-pass3-nosearch.jsonl (14 rows, grep,
  find and git-read broken by the wall).

## Numbers (sums over 15 runs)
| arm | tokens | of base | turns | wall s | scorer ok | verified |
|---|---|---|---|---|---|---|
| base | 2,615,026 | 100% | 143 | 1,217 | 13 | 15 |
| base2 | 2,956,957 | 113% | 157 | 1,243 | 14 | 15 |
| cm-on | 2,929,119 | 112% | 148 | 1,187 | 14 | 15 |
| cm-mixed | 2,491,636 | 95% | 163 | 1,247 | 15 | 15 |
| cm-only | 2,379,550 | 91% | 147 | 1,180 | 13 | 14 |

Median growth of the parent's context per call: 1,145 / 1,089 / 1,168 / 1,070 / 1,050.

## Every scorer fail, read
Five are correct answers the scorer misorders because the ANSWER line names
the write first and the chain after ("written by X, reached from A -> B"):
base T1 4, base T2 3, base2 T2 5, cm-on T2 3, cm-only T2 2. All expected names
present, chain in the right order in the line. Verified correct. This is the
known v4 false fail; the next task file must fix the answer form.

One is a real wrong answer: **cm-only T3 1** leaves out runForeground and says
execute calls Spawn directly. Cause, from the session: script 3 read
subagent/agent.go (200 lines) and a grep in one script; the output was 2,492
tokens and the guard cut the middle of it, which held agent.go:128-135
(the call to and the declaration of runForeground). The marker told the model;
it did not read again, later grepped `s.runner.Spawn` (agent.go:138) and put
that line inside execute. The cap dropped the fact and the model did not
recover: I count it harness-contributed. Section 12: cm-only has a
harness-caused wrong answer and one fewer verified than base.

Passes judged from the report body (ANSWER line missing or incomplete), read:
cm-only T1 4 (no ANSWER line, report chain right), base T2 5 (line gives
finishRun -> writeTree, report names readTree between them). Both correct.
The other 67 passes had their order read mechanically from the ANSWER line; I
did not reread those.

## Lines (13a, trace: no worse than controls + 10%, facts)
control gap 52,372 tokens (sum of medians), 1 turn.
- cm-on: share 1.119, FAILS no_worse_tokens. Used a script in 1 of 15 runs, so
  it is a third control with a bigger first request (8,500 against 7,726).
- cm-mixed: share 0.903, passes all three.
- cm-only: share 0.921, passes the lines, fails the section 12 accuracy bar.

## Wall time
Per-run wall time is the same in every arm (sum 1,180-1,247 s). Tokens saved
are cached prefix, not model time.

## Cap
Scripts cut by the output cap: cm-mixed 11 of 95, cm-only 14 of 147. One of
the 25 cost an answer. The cut takes the middle of the output, which is the
worst place for a file read. This reopens optimization 2.
