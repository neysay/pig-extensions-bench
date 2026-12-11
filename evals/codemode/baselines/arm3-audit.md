# Arm 3 audit and section 12 pass 1 (Claude, 2026-12-09)

Recomputed from the child session files, not from the rows.
Script: /private/tmp/claude-501/s/063230717537/scratchpad/arm3audit.py

## Integrity

- 76 rows: 75 valid, 1 void. Every slot (5 arms x 3 tasks x 5 runs) filled once.
- Void: base M1 run 1, status cancelled, 2 child turns, 17,222 tokens, rerun clean. Reason string is the 11b wording defect.
- All 75 valid rows: tree `arm3-b5261d55c8d9`, status ok.
- Tasks sha256 `64d0d1a778244982`, frozen scorer `af14e77a77d0f2f5`: both match section 11.
- Row turns and tokens equal my recount on all 75. Row facts equal my whole-report rescoring on all 75.
- Void checks: cm-only made no direct call but codemode; cm-mixed first request 4,616 to 4,636 (under 6,000) and no direct call to a hidden tool; base arms never called codemode.
- First-request tokens: base 7,805-7,819, base2 7,807-7,821, cm-on 8,566-8,586, cm-mixed 4,616-4,636, cm-only 6,355-6,375.

## Efficiency (sum of the three task medians)

| | base | base2 | cm-on | cm-mixed | cm-only |
|---|---|---|---|---|---|
| tokens processed | 792,846 | 716,531 | 356,315 (45%) | 285,509 (36%) | 362,157 (46%) |
| turns with a tool call | 24 | 24 | 19 | 24 | 28 |
| wall seconds | 518 | 522 | 228 | 237 | 286 |
| final child context, median | 31,555 | 28,607 | 26,502 | 14,377 | 17,448 |

Per task, tokens: M1 448,147 / 434,342 / 80,079 / 77,444 / 157,169. M2 165,333 / 129,004 / 108,511 / 109,197 / 110,720. M3 179,366 / 153,185 / 167,725 / 98,868 / 94,268.
Per task, turns: M1 10/9/6/9/13. M2 7/7/6/7/8. M3 7/8/7/8/7.

## Accuracy

| correct of 5 | base | base2 | cm-on | cm-mixed | cm-only |
|---|---|---|---|---|---|
| M1 frozen scorer, ANSWER line | 5 | 4 | 5 | 5 | 5 |
| M2 | 5 | 5 | 5 | 4 | 5 |
| M3 | 3 | 4 | 5 | 5 | 5 |
| total, frozen | 13 | 13 | 15 | 14 | 15 |
| **total, verified (read)** | **15** | **15** | **15** | **15** | **15** |
| whole report, frozen (for comparison) | 3 | 3 | 4 | 5 | 3 |

Arm 2 on the same tasks (ANSWER line, frozen scorer): M1 4/2/2/2/0. The codemode arms' M1 went from 2, 2, 0 to 5, 5, 5 with the ceiling fix.

## Section 12 step 1: scorer accuracy

I read all 75 ANSWER lines, not a sample, against expects I recomputed with a
second script (Go AST over the HEAD export: scratchpad/expect2/main.go). The
three expects are right: M1 57/46/43/42/36 with runs.go sixth at 34; M2 five
files; M3 six files with background.go at one call.

- False passes: 0.
- False fails: 5 of 5. Every answer the frozen scorer fails is correct.
  - base2 M1 2: "next is subagent/runs.go with 35" (runner-up in prose).
  - base2 M3 1, base M3 5: "background.go calls only one ... excluded".
  - cm-mixed M2 2: "agent.go/extension.go/panes.go/child.go" read as one path.
  - base M3 3: bare names, "agent.go, child.go, ...".
- Task defect, no score effect: M2 and M3 do not say whether the defining file
  counts. 26 of 50 answers hedge on it. The scorer already allows it either
  way through task["files"]. The prompt should say "other than guard.go itself".

Fix: `/tmp/bench/score_v3.py` (sha `68072af3bbb5f916`) with
`/tmp/bench/score_v3_fixtures.py` (sha `c2862664c7c15110`, 18 fixtures: the
false fails above as real text, plus eight made-up wrong answers that must
fail). score_arm2.py is untouched. v3 scores arm 3 at 15 of 15 in every arm,
the same as my read.

Limit, stated plainly: v3 judges prose by cue words and I fitted it on these
75 answers. It took three rounds; each round fixed one false fail and exposed
another ("Excluding the defining file, ...", "outside guard.go itself",
"`_test.go` excluded"). It is not a judge to trust unread. The durable fix is
in the task, not the scorer: ask for the paths in a fixed form on the ANSWER
line and score only that. That is a task change, so it belongs to the standing
eval's next task file, not to this arm.

## Section 12 step 2: arm accuracy

Verified-correct 15 of 15 in all five arms. No verified-wrong answer on
cm-mixed or cm-only, so no cause to assign. Neither is below base in total or
on any task.

## Section 11 lines

Controls agree on all three tasks (M1 5/4, M2 5/5, M3 3/4 frozen), so all three
are judged. Base gap: tokens 76,315, turns 0.

| | 1 tokens <= 75% | 2 turns (gap-aware) | 3 effect > 2 gaps | 5 facts |
|---|---|---|---|---|
| cm-on | pass (45%) | pass (19) | pass | pass |
| cm-mixed | pass (36%) | pass (24) | pass | pass |
| cm-only | pass (46%) | **fail (28 against 24, gap 0)** | pass | pass |

cm-only's extra turns are M1: 4, 9, 13, 14, 15 against base 8, 8, 10, 10, 10.

## Scripts and the refusal note

| | runs with a script | scripts | failed | output cut at the cap |
|---|---|---|---|---|
| cm-on | 9 of 15 | 35 | 2 | 4 |
| cm-mixed | 15 of 15 | 112 | 2 | 13 |
| cm-only | 15 of 15 | 131 | 1 | 16 |

One run carried the refused note: cm-on M2 run 4. Its script looped 29 files x
26 names = 754 greps; 200 ran, 554 were refused, the note said so, the model
redid the work in two smaller scripts and answered correctly. That is the fix
doing its job in the arm, not only in my live check. No cm-mixed or cm-only
script hit a ceiling. `details.refused` is 0 in that row: it counts guard
refusals of direct calls, not refused calls inside a script.

## What this pass does not show

- Five runs a cell. 15 of 15 says no defect of arm 2's size is left; it cannot
  see a one-in-ten failure.
- No trace tasks ran on the fixed tree. Trace accuracy rests on arm 2 (old
  tree, T1 expect corrected in 9g).
- The output cap cuts 12% of cm-mixed scripts (13 of 112) and 12% of cm-only
  scripts (16 of 131). No correctness cost; no clear turn cost either (cm-mixed
  runs with a cut: 6-10 turns, without: 6-11).

Correction, 2026-12-09: this file first said 5, 18 and 25 cut scripts (16% and
19%) and "it cost turns". My detector matched the word "truncated" in the
scripts' own output. Recounted on the guard's marker "[The rest was dropped":
4, 13 and 16. Arm 2's cut counts (5, 20, 42) used the same detector and are
overstated in the same way.
