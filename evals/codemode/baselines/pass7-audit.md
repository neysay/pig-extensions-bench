# Pass 7 audit: cm-mixed, cm-batch, cm-batch2, twelve runs (2026-12-10)

File `work/codemode/results-pass7.jsonl`, tree `arm9-5a7ad0f4d5dc`, tasks
`7cc67a0ab047fe93`, scorer `score_v4 a5d1d536bcc5d0d1`, started 02:47:47,
ended about 07:20. Criteria: CRITERIA.md section 18, frozen before the first
row.

## Integrity

219 rows, 216 valid, three voids, one tree, no slot missing or twice, no row
mismatch, no arm breach, no outside call in a valid row, no broken tool.

| Void | Reason | Read outside? |
|---|---|---|
| cm-mixed T2 run 3 | mistyped its run directory (`/private/var/folders_/...`) | no, the path does not exist |
| cm-batch T3 run 7 | a script named `..`; refused by the sandbox | no |
| cm-batch2 M1 run 10 | a script named `~` | not checked beyond the rule; the sandbox closes the home directory |

One wall refusal in the pass (cm-batch T3 run 7). All three slots were rerun.

## Accuracy

Ten rows marked wrong by the scorer; I read all ten.

- Six are the T2 ordering false fail (answer names the writer first, then
  walks the path): cm-mixed runs 8 and 10, cm-batch runs 1 and 3, cm-batch2
  runs 6 and 11.
- cm-mixed M1 run 2 is correct: it names the five and adds `subagent/runs.go`
  as "next highest". False fail.
- Three are wrong:
  - cm-mixed M1 run 6. One `grep` for `^func ` over the whole repository
    returned 626 lines: the grep tool's own size limit cut it, and the limit
    notice was one more line the script's pattern discarded. The script
    counted a partial listing. See "a hazard" below.
  - cm-batch M1 run 4. `read_files` returns the first 400 lines of a long
    file; the script recounted ten long files and its parse of the rest lost
    others (`subagent/rexpanes.go` among them). No script output was cut.
  - cm-batch2 M3 run 3. The script's list of `runs.go` functions left out
    `readTree` and `writeTree`, so `rexpanes.go` counted one call. A model
    error.

Verified correct, of 72: cm-mixed 71, cm-batch 71, cm-batch2 71.

## Section 18

| Arm | A accuracy | T trace tokens <= 90% | M mechanical tokens <= 105% | Verdict |
|---|---|---|---|---|
| cm-batch | pass (71 = 71; no task two fewer) | FAIL 95.6% | FAIL 112.8% | fails |
| cm-batch2 | pass (71 = 71; no task two fewer) | FAIL 96.0% | FAIL 105.6% | fails |

Neither passes. Both sentences are removed and mixed stays.

## Sums

| Group | Arm | Verified | Tokens, sum | vs cm-mixed | Tokens, median | Turns | vs cm-mixed | Wall s, sum | Direct calls | Scripts | Cut scripts |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Trace | cm-mixed | 36/36 | 5,423,570 | 100.0% | 107,236 | 341 | 100.0% | 2,706 | 436 | 67 | 6 |
| Trace | cm-batch | 36/36 | 5,185,048 | 95.6% | 99,732 | 319 | 93.5% | 2,836 | 479 | 33 | 0 |
| Trace | cm-batch2 | 36/36 | 5,204,933 | 96.0% | 119,225 | 344 | 100.9% | 2,750 | 430 | 70 | 5 |
| Mechanical | cm-mixed | 35/36 | 3,001,124 | 100.0% | 88,602 | 246 | 100.0% | 2,587 | 38 | 221 | 24 |
| Mechanical | cm-batch | 35/36 | 3,385,471 | 112.8% | 97,563 | 248 | 100.8% | 2,653 | 69 | 213 | 21 |
| Mechanical | cm-batch2 | 35/36 | 3,169,939 | 105.6% | 86,645 | 255 | 103.7% | 2,720 | 71 | 218 | 16 |
| All | cm-mixed | 71/72 | 8,424,694 | 100.0% | 90,090 | 587 | 100.0% | 5,292 | 474 | 288 | 30 |
| All | cm-batch | 71/72 | 8,570,519 | 101.7% | 99,250 | 567 | 96.6% | 5,489 | 548 | 246 | 21 |
| All | cm-batch2 | 71/72 | 8,374,872 | 99.4% | 94,918 | 599 | 102.0% | 5,470 | 501 | 288 | 21 |

Per task, tokens against cm-mixed: cm-batch T1 104.2%, T2 79.7%, T3 98.1%, M1
107.6%, M2 114.8%, M3 114.9%. cm-batch2 T1 115.3%, T2 85.2%, T3 93.2%, M1
117.8%, M2 109.3%, M3 91.3%.

## Reported, not judged

- Share of turns with two calls, trace: cm-mixed 45.7%, cm-batch 59.2%,
  cm-batch2 42.7%. Mechanical: 5.3%, 13.7%, 11.8%.
- Turns with three or more calls, all tasks: 3, 2, 6.
- Runs of 19 or more turns: cm-mixed 2, cm-batch 0, cm-batch2 3.
- Mechanical tasks, direct calls and scripts: cm-mixed 38 and 221, cm-batch 69
  and 213, cm-batch2 71 and 218.
- Permutation tests against cm-mixed, per run, normalised by task: cm-batch
  trace tokens -6.8% (p 0.33), mechanical +11.7% (p 0.13); cm-batch2 trace
  -2.9% (p 0.68), mechanical +5.4% (p 0.57).

## Readings

1. Pass 6's 21% trace saving for the batch sentence did not hold: at twelve
   runs it is 4%, inside the noise. The pass 6 gap was mostly the two long
   cm-mixed T3 runs.
2. The sentence does change behaviour, as in pass 6: more two-call turns
   (46% to 59% on traces), fewer scripts on traces (67 to 33), no run of 19 or
   more turns. That bought 6% fewer trace turns and no token saving, because
   the two-call turns were direct reads that carry more text per turn
   (context per turn 16,254 against 15,904).
3. On the mechanical tasks it costs tokens, as in pass 6 (116% then, 113%
   now): direct calls nearly double. This is the one effect that repeated in
   size across both passes.
4. The sharper sentence did not do what it said: three-or-more-call turns and
   scripts are where cm-mixed's are, and two-call turns did not rise.
5. cm-mixed's own two-call share was 33% in pass 6 and 46% here with the same
   brief. The baseline moves that much between passes.

## A hazard found while reading, not part of the verdict

A tool's own limit notice is lost inside a script. cm-mixed M1 run 6 grepped
the whole repository in one call; the grep tool cut its result at its size
limit and said so in a bracketed last line; the script matched lines against
`path:line:` and dropped the notice with everything else that did not match.
The model saw "lines: 626" and a wrong top five, checked the wrong five files
one by one, and answered. With direct tools the model reads the notice itself.
M1 sessions in this pass carry the notices `[N.NKB limit reached]` 24 times
and `[N matches limit reached...]` 29 times in results; how many were seen by
the model and how many only by a script is not counted yet. A fix on the
codemode side would be the one the refused-call note already uses: a line in
the script's result when a call inside it returned a limit notice.
