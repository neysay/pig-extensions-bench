# Pass 6 audit: eight arms, six tasks (2026-12-10)

File `work/codemode/results-pass6.jsonl`, tree `arm8-da3120e56d04`, tasks
`7cc67a0ab047fe93`, scorer `score_v4 a5d1d536bcc5d0d1`, started 2026-12-09
18:56:32, ended 2026-12-10 01:49. Criteria: CRITERIA.md section 16, frozen
before the first row. Tool output: `python3 -m pigbench.audit evals/codemode
work/codemode/results-pass6.jsonl --wrong`.

## Integrity

- 241 rows, 240 valid, one void, one tree, no slot missing or twice, no row
  mismatch, no arm breach.
- Void: cm-both M3 run 1. The child mistyped its own run directory
  (`/private/var/folders_/...`, with an underscore) in one `read` and one `ls`.
  The path does not exist; nothing outside was read. The void rule fired on the
  path and the rerun was clean.
- Outside calls in valid rows: 0 of 240.
- "Tool broken by the environment: 1 (cm-only)" is cm-only T3 run 1, a script
  that listed `..` and was refused by the sandbox. It is a refused attempt to
  leave, not a broken tool. `session.broken_tools` should not count a refusal
  on a path outside the run's repository, and `session.outside_calls` should
  resolve relative `..` paths. Both are open fixes in my files.
- Script calls refused by the guard: cm-only M1 run 3 (12), cm-recipe M1 run 5
  (1), cm-recipe M3 run 2 (1), cm-both M1 run 2 (1). All four answers correct.

## Accuracy

Six rows are marked wrong by the scorer. I read all six.

| Row | Scorer | Read | Cause |
|---|---|---|---|
| cm-on T2 run 2 | order | correct | answer names `writeTree` first, then walks the path |
| cm-on T2 run 4 | order | correct | same |
| cm-recipe T2 run 3 | order | correct | same |
| base M3 run 3 | extra `background.go` | correct | answer names it as excluded, without the `subagent/` prefix the ruled-out check looks for |
| base2 M1 run 2 | missing `subagent/background.go` | wrong | the model's own count put `subagent/runs.go` fifth; plain arm, no script |
| cm-both M3 run 5 | missing `subagent/extension.go` | wrong | the model's script counted one function name per matching line; `extension.go:88` calls `runsRootFor(sessionPath(ctx))` on one line. No script output was cut. A model error, not caused by the harness |

Verified correct, of 30: base 30, base2 29, cm-on 30, cm-mixed 30, cm-only 30,
cm-recipe 30, cm-batch 30, cm-both 29.

Four of the six scorer fails are false. Both false-fail classes are known
limits of score_v4 and want a fixed answer form in the next tasks file.

## Sums, all six tasks, 30 runs per arm

| Arm | Verified | Tokens, sum | vs cm-mixed | Tokens, median | Turns | vs cm-mixed | Wall s, sum | Direct calls | Scripts | Cut scripts |
|---|---|---|---|---|---|---|---|---|---|---|
| base | 30/30 | 5,878,339 | 150.5% | 156,528 | 245 | 89.7% | 3,744 | 632 | 0 | 0 |
| base2 | 29/30 | 6,293,545 | 161.1% | 146,984 | 270 | 98.9% | 3,885 | 654 | 0 | 0 |
| cm-on | 30/30 | 5,125,192 | 131.2% | 138,636 | 249 | 91.2% | 3,067 | 301 | 73 | 5 |
| cm-mixed | 30/30 | 3,906,136 | 100.0% | 94,540 | 273 | 100.0% | 2,848 | 190 | 143 | 11 |
| cm-only | 30/30 | 3,687,609 | 94.4% | 109,946 | 258 | 94.5% | 2,745 | 0 | 258 | 35 |
| cm-recipe | 30/30 | 3,663,945 | 93.8% | 105,401 | 266 | 97.4% | 2,916 | 177 | 149 | 9 |
| cm-batch | 30/30 | 3,589,817 | 91.9% | 104,606 | 251 | 91.9% | 2,679 | 194 | 138 | 8 |
| cm-both | 29/30 | 3,499,595 | 89.6% | 97,247 | 244 | 89.4% | 2,650 | 220 | 112 | 15 |

Trace tasks (T1-T3), 15 runs per arm:

| Arm | Verified | Tokens, sum | vs cm-mixed | Turns | vs cm-mixed | Wall s, sum |
|---|---|---|---|---|---|---|
| base | 15/15 | 2,284,237 | 90.3% | 120 | 75.9% | 1,216 |
| base2 | 15/15 | 2,776,009 | 109.7% | 148 | 93.7% | 1,452 |
| cm-on | 15/15 | 2,905,967 | 114.9% | 140 | 88.6% | 1,427 |
| cm-mixed | 15/15 | 2,529,502 | 100.0% | 158 | 100.0% | 1,445 |
| cm-only | 15/15 | 2,117,864 | 83.7% | 138 | 87.3% | 1,263 |
| cm-recipe | 15/15 | 1,971,986 | 78.0% | 137 | 86.7% | 1,256 |
| cm-batch | 15/15 | 1,987,628 | 78.6% | 129 | 81.6% | 1,209 |
| cm-both | 15/15 | 2,331,854 | 92.2% | 147 | 93.0% | 1,305 |

Mechanical tasks (M1-M3), 15 runs per arm:

| Arm | Verified | Tokens, sum | vs cm-mixed | Turns | vs cm-mixed | Wall s, sum |
|---|---|---|---|---|---|---|
| base | 15/15 | 3,594,102 | 261.1% | 125 | 108.7% | 2,527 |
| base2 | 14/15 | 3,517,536 | 255.5% | 122 | 106.1% | 2,433 |
| cm-on | 15/15 | 2,219,225 | 161.2% | 109 | 94.8% | 1,641 |
| cm-mixed | 15/15 | 1,376,634 | 100.0% | 115 | 100.0% | 1,403 |
| cm-only | 15/15 | 1,569,745 | 114.0% | 120 | 104.3% | 1,482 |
| cm-recipe | 15/15 | 1,691,959 | 122.9% | 129 | 112.2% | 1,660 |
| cm-batch | 15/15 | 1,602,189 | 116.4% | 122 | 106.1% | 1,470 |
| cm-both | 14/15 | 1,167,741 | 84.8% | 97 | 84.3% | 1,345 |

## Section 16, each variation against cm-mixed

| Arm | A accuracy | R1 trace tokens <= 85% | R3 mechanical tokens <= 110% | B1 turns <= 85% | B2 tokens <= 100% | Verdict |
|---|---|---|---|---|---|---|
| cm-recipe | pass (30 = 30) | pass (78.0%) | FAIL (122.9%) | n/a | n/a | fails |
| cm-batch | pass (30 = 30) | n/a | n/a | FAIL (91.9%) | pass (91.9%) | fails |
| cm-both | FAIL (29 < 30) | FAIL (92.2%) | pass (84.8%) | FAIL (89.4%) | pass (89.6%) | fails |

No variation meets its lines. By section 16, mixed stays as it is and the
recipe and batch sentences are removed from the code.

## Sections 12, 13, 13a, the tool's lines

- Mechanical: every codemode arm passes (tokens, turns, effect, facts).
- Trace: cm-mixed, cm-only, cm-recipe and cm-batch pass. cm-on is marked failing
  on facts for T2 (3 of 5); both fails are scorer false fails, so on verified
  answers it passes. cm-both fails no_worse_turns.
- Section 12 accuracy bar against base (30 verified): cm-both has 29, one fewer
  in total, so it fails the bar. Every other codemode arm has 30.

## The controls

base and base2 are the same configuration. They differ by 7% on all-task
tokens, by 21.5% on trace tokens and by 10% on turns. A gap between two arms
smaller than that on the trace tasks is inside the noise of five runs.
cm-mixed against base on trace tokens: 110.7% this pass, 95% in pass 3.

## Reported, not judged

Calls per turn (median of runs): base 2.58, base2 2.42, cm-on 1.5, cm-mixed
1.22, cm-only 1.0, cm-recipe 1.23, cm-batch 1.32, cm-both 1.36.

Turns with three or more tool calls, of turns with any call: base 49 of 245,
base2 44 of 270, cm-on 1 of 249, cm-mixed 0 of 273, cm-recipe 0 of 266,
cm-batch 2 of 251, cm-both 2 of 244. The batch sentence did not raise calls per
turn. The plain arms do send three or more calls in a turn; the arms with
codemode almost never do.

Direct reads with no limit or a limit over 150 lines, of direct reads: base 37
of 159, base2 42 of 175, cm-on 39 of 112, cm-mixed 37 of 82, cm-recipe 28 of
83, cm-batch 36 of 84, cm-both 33 of 97.

Scripts: runs with a script, scripts, failed, cut. cm-on 14, 73, 6, 5.
cm-mixed 24, 143, 6, 11. cm-only 30, 258, 4, 35. cm-recipe 21, 149, 7, 9.
cm-batch 22, 138, 5, 8. cm-both 23, 112, 4, 15.

`pigbench.batch`, later calls already known / mergeable turns, trace tasks
summed: base 117 / 56, cm-mixed 86 / 59, cm-recipe 74 / 45, cm-batch 80 / 42,
cm-both 92 / 54. Heuristic, an upper bound.

Not computed: scripts following the recipe, cut-then-re-read.

## Readings

1. Codemode in mixed form costs two thirds of the plain tools' tokens over the
   six tasks (cm-mixed 66% of base) and three quarters of the wall time, at
   equal verified accuracy. The gain is on the mechanical tasks (38% of base's
   tokens); on the trace tasks it is inside the noise.
2. The recipe sentence cut trace tokens (almost all on T3) and raised
   mechanical tokens. It wrote no scripts on T1 and one on T2.
3. The batch sentence did not do what it was written to do: calls per turn
   stayed at two or fewer. Its token saving on the trace tasks is of the size of
   the gap between the two controls.
4. Both sentences together were the cheapest arm on the mechanical tasks and
   worse than either alone on the trace tasks, with one wrong answer. With five
   runs a task this pass cannot say whether that is an interaction or noise.

## After the pass: the two audit fixes (2026-12-10)

- `session.outside_calls` now resolves any quoted relative path with a `..`
  segment, in direct arguments and inside script code. `session.broken_tools`
  no longer counts a permission refusal that names only paths outside the
  run's repository; `session.wall_refusals` reports those, and the audit
  prints them per arm. Self-tests added; `check.sh` passes.
- Rerun on this pass's 241 sessions: one new outside call and one wall
  refusal, both cm-only T3 run 1 (the `ls ..` already described), and no
  broken tool. No other row changes.
- Under the fixed rule that row would have been voided and rerun. It was not,
  because the rule in force during the pass did not see it. Its answer is
  verified correct, the sandbox refused the listing so nothing outside was
  read, and cm-only is not judged in section 16. No verdict changes.
