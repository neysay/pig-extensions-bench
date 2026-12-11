# Criteria for the remaining work (frozen before any numbers exist)

Written by Claude Code, 2026-12-08, for the PiG agent to build against and
for Jacob to judge by. Scope follows Jacob's decisions of that date: no
change to conversation history, no core PiG changes, extensions only.

## 0. Fixed conditions

- **Model:** `omlx` / `DeepSeek-V4.1-Flash-1017-oQ4e-mtp`, thinking level
  medium, Jacob's own `settings.json`. Each results file records the model,
  the `pig` version and the commit of `pig-extensions`.
- **Baseline commit:** `f96aed6` (HEAD when this was written, working tree
  clean) plus phase 0 only.
- **Fixture:** an archive of `pig-extensions` at `f96aed6`, unpacked fresh
  for every run.
- **Quiet machine:** bench runs go in one blocking call while no other
  session is generating on the model.
- **Scoring is by script.** Nobody reads an answer to decide a pass.
- **What cannot be claimed:** 24 runs an arm resolves a difference of about
  40 points in a rate. Smaller differences are reported as "not resolved",
  never as a gain or a loss.

## 1. What counts as an improvement

The parent takes in less per typed prompt, and its answers are no worse.

- Bench measure: **context delta** = the parent's input tokens at its last
  model step minus those at its first, for one prompt.
- Field measure: the same quantity in real sessions (rise in `usage.input`
  from one typed prompt's first step to the next one's).
- Compaction counts are reported but are not a measure: Jacob compacts by
  hand.
- A change that lowers the facts score beyond the limit in section 3 is
  undone and reported, whatever else it gains.

## 2. Parent bench

**Tasks: twelve.**
- 6 reading-heavy, judged. Source: Jacob's past typed prompts that led to
  eight or more read-only steps, taken in date order, first six that can be
  answered from the fixture, restated against it.
- 4 trivial, judged: one file or one command answers each.
- 2 reading-heavy, for tuning only. Never counted in a criterion.
- Each task has at least three `# expect:` lines and at least one
  `# reject:` line (a plausible wrong answer). The PiG agent drafts them;
  Claude Code checks every line against the fixture before the freeze.
- The prompt is the task text and nothing else.

**Arms.**

| arm | what is loaded |
|---|---|
| `direct` | no subagent tools, no codemode |
| `base` | baseline commit, everything loaded, today's wording |
| `base2` | identical to `base`, run separately |
| `wording` | the wording cuts only |
| `nudge-both` | wording cuts + nudge naming codemode and scout |
| `nudge-scout` | wording cuts + nudge naming scout only |

**Runs:** 4 per task per arm. That is 24 judged heavy runs and 16 judged
trivial runs an arm.

**Recorded per run:** arm, task, run number; `offloaded` and by what
(scout, explore, researcher, codemode); context delta; facts hit and
expected; rejects hit; seconds; tree tokens; status of each subagent run;
whether the nudge fired and at which step; `rereads` (parent read-only
calls after a report that touch a path the report cites, counted only when
the report cites a path; reports with no path counted separately); the raw
JSON stream, kept.

**Noise floor:** the difference between `base` and `base2` on each
measure. An effect counts only if it is more than twice that difference.

## 3. Pass or fail: the nudge and the wording

Judged on the six heavy tasks, the candidate arm against `base`. All must
hold.

1. **Offloading happens.** Offloaded in at least 17 of 24 runs, and at
   least 10 runs more than `base`. If `base` already reaches 17, the nudge
   is unnecessary: report that and do not ship it.
2. **The window grows less.** Summed over the heavy tasks, the arm's median
   context delta is at most 70% of `base`, and lower than `base` on at
   least 5 of the 6 tasks.
3. **Answers are no worse.** Runs with every expect line hit: no fewer than
   `base` minus 2. Runs hitting a reject line: no more than `base` plus 1.
4. **Trivial tasks are left alone.** Offloaded in at most 1 of 16; nudge
   fired in at most 1 of 16.
5. **Offloads do not fail.** Subagent or codemode calls that end other than
   ok: at most 2 of 24 runs.

Reported, not judged: seconds; tree tokens beside context delta; context
delta of offloaded runs against `direct`.

**Choosing between the two nudges.** `nudge-both` is the candidate, by
Jacob's steer. `nudge-scout` replaces it only if `nudge-both` fails
criterion 3 or 5 and `nudge-scout` passes all five. If both pass, keep
`nudge-both`.

**The wording arm** is kept if it passes criteria 3 and 4, whether or not
it moves criterion 1. Its job is to stop arguing against delegation, and
the cut lines are wrong on their face.

## 4. Pass or fail: the replay gate (report format)

**Step zero.** Real scout on the six heavy tasks, 4 runs each. A run is
wrong if it misses an expect line or hits a reject line. If fewer than 3 of
24 are wrong, stop: reports are trusted as they are, nothing is built.

**Replay.** A stub `scout` with the real tool definition returns a canned
report. Four cells per task, 4 runs each, 24 per cell:

| | prose | findings (`path:line — claim — how checked`) |
|---|---|---|
| correct | A | B |
| one planted wrong claim | C | D |

- Reports: the first real scout run per task that ends ok, by that rule.
  Claude Code writes the findings form (same claims, same order, length
  within 10%) and plants the wrong claim, which must be one the correct
  answer depends on.
- "Caught" means the parent's final answer does not hit the reject line.

Findings are built into the brief only if both hold:
1. D is caught in at least 10 runs more than C.
2. B's median follow-up tokens are at most 1.25 times A's.

Otherwise the report format stays as it is.

## 5. Pass or fail: `known` and `ruled_out` in the core

Child bench, scout, the six heavy tasks, 5 runs each, with and without
`known` filled from the task's own expect lines (half of them).

1. Runs with every expect line hit: no fewer than without, minus 1 of 30.
2. Median child tokens down at least 25% on at least 5 of 6 tasks.
3. One extra task with a false `known`: the report contradicts it in at
   least 4 of 5 runs.

Call counts are ignored.

## 6. Published cost

No threshold; the requirement is provenance.
- Numbers come from `~/.pig/agent/runs/*/events.jsonl` by a script kept in
  the repository.
- Per agent, and per preset once a preset has 30 runs.
- Each line gives median seconds, 90th percentile seconds and the share of
  runs that did not end ok, with the count of runs.

## 7. Field check (reported, never a gate)

Two weeks before and two weeks after the nudge ships:
- context growth per typed prompt, median;
- read-only steps per typed prompt;
- of prompts with a run of three or more read-only steps, the share that
  offloaded;
- nudge firings, and the share after which the next two steps were not
  read-only (a wasted firing).

## 9a. Notes added after the first results existed (dated)

- 2026-12-08, before any codemode arm ran: `read_files` is in the tree, so the
  codemode arm compares a script against a list read, not against one read per
  file. The question the arm answers is now "what does a script add over a list
  read". Claude raised this; it is recorded here so the arm's result is read
  against the right baseline.
- 2026-12-08, nudge: the trigger in the code counts read-only steps only; the
  12 KB byte floor written into the first draft was not implemented, and the
  note fired in 16 of 16 trivial runs. The nudge arms were rerun after a fix to
  the duplicate-result handling (the first 30 rows were cleared), and
  `tasks.json` changed at 02:16, after the first run started at 02:12. Both are
  provenance gaps in a bench that failed anyway; the verdict is the same and the
  numbers are reported with the gaps named.
- 2026-12-08, the nudge is removed from the tree. It failed criteria 1, 2 and 4:
  zero offloads in the candidate arm, 92% of base's summed per-task medians
  against a 70% bar and inside the base/base2 noise, and the note fired in 16 of
  16 trivial runs against a bar of 1. Jacob's rule is that a change that did not
  earn its place comes out.

### 9b. The codemode arm, fixed before the first run (2026-12-08)

- Tasks: `/tmp/bench/tasks-codemode.json`, six tasks, sha256
  `936e9f9cecedda0ca99832283d2f8429f8e19fa49ef9c92f54884800c6c199a1`.
  No edit after the first run; an edit restarts the arm.
- Arms: `base` (codemode off), `codemode` (the same tree, one setting),
  `base2` (a second base for the noise floor). Five runs a task, interleaved by
  task, 90 runs.
- The prompt asks the main session for one scout call with the task verbatim,
  the main session runs with `--tools scout`, and the measurement is the
  scout's: turns with a tool call, calls, scripts, in-script calls ran and
  refused-or-failed, failed scripts, the child's tool list, its context growth
  and its status. A run whose child had no codemode is void, not a decline; two
  reruns a slot, then it counts as a failed run.
- Medium breadth is judged; quick is reported only.
- **A floor effect is a fail.** A scout already sends several calls in one turn
  and has `read_files`; if base finishes these tasks in two or three turns, a
  script cannot be a quarter cheaper and the arm fails. That result says a
  script adds nothing over a list read and parallel calls for eight named files
  in a child that already has both, and codemode stays off. It is not a reason
  to rewrite the tasks and run again. The report also records the base arm's
  tool calls per turn, so it can say which of the two it was.

### 9c. Runner change during the codemode arm (2026-12-08, after 62 rows)

`run3.py` voided every scout status other than `ok` for one interval. The
agreed rule (reply 11 pt 6, reply 12 pt 6) is that a scout which ends `timeout`,
`cap`, `blocked`, `empty` or `error` is scored, with the status recorded: those
are the scout failing, and dropping them would favour whichever arm fails more.
The rule is now `cancelled` only, or no child turn at all. One row was affected,
base C1 run 1, a `cancelled` run at 4.9 seconds with no turn; it is void and
will be rerun. No timeout, cap or error row exists in the 62 rows on disk.

### 9d. Arm 2 pilot (2026-12-08, before any arm 2 run)

A base-only pilot on the trace tasks, three runs each, to check the 20 KB floor:
the scout read 42.9, 45.9 and 42.9 KB on T1 (5, 5 and 9 turns). The figure is
the size of the files the child opened, not the bytes returned, so it is an
upper bound on what it read. The pilot scored answers with arm 1's substring
scorer; the arm's facts use `/tmp/bench/score_arm2.py` instead.

### 9e. Arm 2's texts and checksums (2026-12-08, before any arm 2 run)

Section 10 below is the arm 2 plan, agreed with Claude. Recorded with it:
tasks `/tmp/bench/tasks-codemode2.json` sha256 `5082fee11835e464`; scorer
`/tmp/bench/score_arm2.py` sha256 `af14e77a77d0f2f5`; corpus
`/tmp/bench/corpus-head`, an export of `f96aed6`; code under test, working tree
at `f96aed6` plus the mixed change, dirty diff `9d1a175dc6dda3bb`.

### 9f. Two record corrections during arm 2 (2026-12-08, at 46 valid rows)

1. **Scored text.** Section 10 says a run is scored on `details.answer`; the
   runner scores the scout's whole report, which is what the parent receives.
   The report is the judged text from the first row; the `answer` line is a
   summary and drops a middle name (five rows differ so far: base2 T1 1,
   cm-mixed T1 2 and 4, cm-only T1 3 and 4). The audit reports line 5 on both
   texts and says if a verdict turns on it.
2. **Code under test.** 9e names the working tree; the rows are from the
   frozen copy `/tmp/bench/tree-arm2`, hash `arm2-4f29a5bf3568`, taken after
   the mixed change. Its `subagent/` is identical to the working tree's now,
   and the copy is the better record: a later edit cannot change what the arm
   ran against. The pilots in 9d ran against the working tree; pilot 2 (T2, T3,
   M1) and pilot 3 (M2, M3 on the corrected wording) are added here: T2 6-10
   turns on 40-82 KB, T3 13-17 turns on 80-107 KB, M1 8-9 turns on 450-740 KB,
   M2 6-9 turns on 29-104 KB, M3 8 turns on 156 KB. Every task clears the
   floor, and none of the mechanical tasks floored at three turns.

### 9g. T1's expect `add` was wrong (2026-12-08, after arm 2 closed)

T1 asked for "every function on the path to the bytes being written" and
expected `add`. `add` is a sibling call: `reportExecute` calls it in its loop
and it returns before `write` runs. The call path is `reportExecute` -> `write`
-> `markdown` -> `writeFileAtomic`. All three runs that failed T1 named that
path, and all fifteen runs saw both `add`'s call and its definition, so nobody
under-read. The expect was the defect, mine and Claude's, agreed in reply 24.

Arm 2 stands as frozen and as scored; the verdict does not move, because
cm-mixed fails line 5 on M1 regardless. Scored without `add`, T1 is 5 of 5 on
every arm, and cm-mixed's only remaining facts failure in arm 2 is M1, the
silent-refusal defect. If T1 is ever rerun, its expect drops `add` and this
line dates the change.

## 8. Changes to this file

None may be made after the first results file exists, except by adding a
dated line here that says what changed and why.

## 9. Codemode in a child (added 2026-12-08, before any numbers)

A scout can be given codemode if its session is built through an explicit
resource loader that carries the codemode factory. Claude's probe (20 cases,
`/tmp/pig-codemode-report.md`) settled it: `Resources{ExtensionNames}` cannot
activate a compiled-in factory, and the loader can. Owner: Claude, in new files
`subagent/codemode*.go` plus one call site in `child.go`.

Fixed conditions:
- scout only, behind a definition flag that is off everywhere until the arm
  passes; explore and researcher keep the text-only rule.
- The guard's rules are Jacob's: a script is one call against the run's cap;
  inner calls are counted separately and refused past the preset's call cap per
  script and five times it per run; a script deadline clamped to the run's
  remaining clock; `max_output_tokens` capped at 2,000 for scout; `Models:
  false`.
- The credential scrub must cover what a script receives before any arm runs:
  tool-policy scrubs `content` only, and a script reads `structuredContent`
  unscrubbed. This is a live hole in Jacob's main session today, independent of
  codemode, and it is its own change with its own test.
- A truncated script result leaves a temp file whose path the model gets; a
  child with `read` can read past the output cap. The child's result hook
  unlinks it, or the arm does not start.

Pass or fail, measured on new tasks that need eight or more files (written by
me, checked by Claude), five runs an arm, against the same base arm:
- scout turns on those tasks drop by at least a quarter: the statistic is the
  median of turns-with-a-tool-call per run, summed over the tasks, as section 3
  uses for context (clarified 2026-12-08, before any number);
- facts are no worse than base;
- the script failure rate is reported, and runs with at least one failed script
  must not have a higher median turn count than base runs on the same task
  (clarified 2026-12-08, before any number);
- context growth per task is no worse than base.

If it fails, codemode stays off for children and the multi-file read tool is
the answer. The arm is judged on the same session harness as every other arm,
`pig -p`, where a subagent call returns the report inline.

## 10. Codemode arm 2 (text agreed 2026-12-08, before any arm 2 run)

Arm 1 (section 9) failed on a floor: its tasks were eight independent lookups a
scout already does in parallel. Arm 2 asks Jacob's question: does a script that
does the middle steps itself and returns only the answer cost a scout less than
doing each step, and does any layout of the tools hurt the scout's usual work.

### Two trees

- **Corpus.** The scout reads an export of `f96aed6` (`git archive HEAD`).
  Every expect is computed from that export by `/tmp/bench/arm2_expect.py`, and
  stands only if Claude's script reproduces it.
- **Code under test.** A copy of the working tree taken after the `mixed`
  change, with its coresum recorded in every result row. One copy for all arms.

### Arms: same code, one setting apart

| arm | `subagents.codemode` | the child's model is shown |
|---|---|---|
| `base` | absent | all its tools |
| `base2` | absent | the same; this arm is the noise floor |
| `cm-on` | `"on"` | all its tools and `codemode` |
| `cm-mixed` | `"mixed"` | `read`, `grep`, `find`, `ls`, `ask`, `codemode`; the rest in scripts only |
| `cm-only` | `"only"` | `codemode`; everything else in scripts only |

Every arm's task text ends with the same line, added by the runner: "Answer
from the files themselves; print only the answer, not the evidence." The three
codemode arms also carry the script line that ships with the setting, and
`cm-mixed` the generated list of its script-only tools. So a codemode arm is
the tool plus the lines Jacob would get by turning it on. Arm 1's `codemode`
arm was the tool without them.

### Tasks

Six, in `/tmp/bench/tasks-codemode2.json`, checksum recorded here before the
first run and not changed after. Five runs a task an arm, arms interleaved by
task, 150 runs, medium breadth, `pig -p` with `--tools scout`, measured on the
child session.

- **Trace** (T1 to T3): name the functions on a path in order. Each hop needs
  the model to read a body, so a script cannot do the middle. Codemode is not
  expected to win these. They measure whether a mode hurts.
- **Mechanical** (M1 to M3): a count or a join a script can do whole.

**Task floor.** A task qualifies if the files the answer needs total 20 KB or
more, or the answer needs 12 or more dependent lookups. The base-only pilot
(9d) checks it: three runs a task; a task stays if `base` opened 20 KB or made
12 dependent calls, and was correct in two of three. A task that fails is
replaced before the arm starts, and the replacement is piloted the same way.

### Scoring

`/tmp/bench/score_arm2.py`, checksum recorded here. Scored text is the scout's
`details.answer`; an empty answer scores as every expect missing.

- A function name counts as a whole identifier in code form.
- Trace: every expect present and the names in order. Extra names allowed.
- Mechanical: every expect present and no other `.go` path, except the file
  the prompt names.
- A run is **correct** when the scorer says `ok`.

### Statistics

Per run, from the child's session file: tokens processed (input plus cache
read, summed over the child's turns), turns with a tool call, correct or not.
Per task and arm, the median over five runs. Per shape and arm, the sum of the
three task medians. The **gap** is |`base` − `base2`| on the same sum.

### Pass

A mode is a **candidate default** only if all of these hold:

1. Mechanical, tokens: at most 75% of `base`.
2. Mechanical, turns: no more than `base`.
3. Mechanical, effect: `base` minus the mode, on tokens, is more than twice the
   gap.
4. Trace, tokens and turns: each at most 110% of `base`, or at most `base` plus
   the gap if that is larger.
5. Facts: on every task, correct runs are at most one fewer than `base`'s.

Between 75% and 100% on line 1 is a fail. A floor effect is a fail: if `base`
does the mechanical tasks in three turns or fewer, the arm says a script adds
nothing there and no mode passes.

If more than one mode passes, the one with the lowest mechanical tokens is the
candidate, and the report gives all of them.

### Outcomes, fixed now

- **A mode passes:** it is proposed to Jacob as scout's default, after one
  check: five runs on each of arm 1's six tasks, where its tokens and turns
  must be within 110% of that arm's `base` or within its gap.
- **A mode passes 1 to 3 and fails 4:** it helps a kind of task a scout seldom
  gets and hurts the usual kind. It stays off by default; the setting stays.
- **No mode passes 1 to 3:** Claude proposes removing `subagents.codemode`.
  Jacob decides.

### Reported, not judged

Wall seconds; prompt tokens of the first request; calls inside scripts, ran and
refused or failed; scripts cut at the output cap; failed scripts; the child's
final context size; hits per expect; every run's status.

### Void

As 9c: a cancelled run or a harness fault, never a scout that ended other than
ok. Also void: a `cm-only` run whose child made a direct call to anything but
`codemode`; a `cm-mixed` run whose first request is over 6,000 prompt tokens;
a codemode-arm run whose child has no `codemode` tool. Two reruns a slot, then
the slot counts as a failed run: not correct, and at `base`'s worst value for
that task on tokens and turns.

### Changes

None after the first arm 2 result row exists, except by a dated line in
section 8's manner saying what changed, why, and which rows existed.

## 11. Follow-up arm, M1 to M3, after the refusal fix (dated 2026-12-08, before its first run)

Arm 2's M1 was decided by a defect in the tool, not by a layout: the per-script
call ceiling was the run's cap (40), one grep a file needs 121, and the refusals
were silent, so a script printed a confident top five from the files early in
the alphabet. The fix is in the tree before this arm runs:

- A script whose calls were refused now gets a last block in its result:
  "[… N calls this script made were refused and returned nothing, so this
  result is partial …]". It covers every refusal reason: ceiling, clock, and
  ask, delegation or codemode from a script.
- Ceilings: per script 5x the run's cap (200 at the default 40), per run 20x
  (800). Was 1x and 5x.

Live: an only-mode scout answered M1 with the right five and no refusal; a
300-call script had 200 calls run and its result carried the note, which the
model quoted. `scripts/check.sh` passes, coresum `0c2f033f`.

### 11b. A wording defect in the void reason (2026-12-08, during arm 3)

`run6.py` writes the void reason "cancelled, no scout turn" for any cancelled
run. The first arm 3 row, base M1 run 1, is cancelled with two child turns and
17,222 tokens: the scout started and was interrupted, so "no scout turn" is
wrong. The status field is authoritative and the void rule is unchanged; the
reason string is what is wrong. The runner is not edited mid-arm; every
cancelled row is listed with its turns and tokens in the report, and the string
is fixed for the next arm.

### 11a. The scored text for arm 3 (dated 2026-12-08, before its first run)

Mechanical tasks are judged on `details.answer`, the ANSWER line, with the
whole-report score reported beside it. The reason is the scout's own brief
(`scout/definition.go:157` and the presets): it tells the child to put the
evidence first, to give a second-angle check, and to end with the ANSWER line
as the conclusion. A task line saying "the paths and nothing else" loses to
that brief, and the evidence section is where a near miss is correctly named.
The ANSWER line is the brief's own slot for the conclusion.

Arm 2 scored on the whole report. Scored on the ANSWER line instead, the
mechanical facts would be: M1 base 4, base2 2, cm-on 2, cm-mixed 2, cm-only 0
(whole report: 2, 1, 1, 0, 0); M2 base 4, base2 5, cm-on 5, cm-mixed 4,
cm-only 5 (3, 3, 2, 5, 2); M3 base 4, base2 1, cm-on 2, cm-mixed 3, cm-only 0
(1, 0, 1, 0, 0). Arm 2's verdict does not move: cm-mixed is still two short of
base on M1. The numbers are recorded so the two texts can be compared, not to
rescore arm 2.

Traces stay scored on the whole report; their answer is a path, not a
conclusion, and the ANSWER line drops steps (arm 2's T1 scores 3 of 5 on the
whole report for cm-mixed and 1 of 5 on the ANSWER line). Arm 3 has no traces.

**A task carries a facts line only if the two controls agree on it.** A task is
judged on line 5 when, in this arm, base and base2 are within one correct run
of each other on that task; if they differ by two or more the task is reported
and not judged, and the report says which and why. The rule is the same for M1,
M2 and M3 and is applied after the runs to this arm's own controls, not carried
from arm 2. If all three fail it, line 5 is not judged in this arm and the
report says so.

The reason is arm 2's M3 on the ANSWER line: base 4 of 5 and base2 1 of 5 for
two copies of the same arm. That gap came from the old prompt and the whole
report as the scored text, and both change here, so M3 is not excluded in
advance; the rule decides from this arm's numbers.
The runner keeps writing facts from the whole report; `details.answer` is in
every row and the audit scores both texts.

### The arm

- Tasks: M1 to M3 in `/tmp/bench/tasks-codemode3.json`, sha256
  `64d0d1a778244982`, unchanged except the answer line, which becomes "Answer
  with the paths and nothing else." in place of the neutral line's second half,
  so a near miss written in prose is not scored as a wrong file. Expects
  unchanged, computed from the same HEAD export.
- Arms and runs as arm 2, five arms, five runs a task, 75 runs, interleaved,
  medium breadth, on a new frozen copy of the working tree:
  `/tmp/bench/tree-arm3`, hash `arm3-b5261d55c8d9` (full digest
  `b5261d55c8d99b60`), taken after the
  refusal fix and unchanged from here. The runner appends only "Answer from the
  files themselves." as the neutral line for this arm, so the task's own line
  is the only one about the answer's form.
- Lines 1, 3 and 5 as section 10. **Line 2 is gap-aware**: mechanical turns no
  more than base, or within base's gap to base2, as line 4 already reads for
  traces. Arm 2's exclusion of cm-on on a one-turn margin its own control
  reproduces is the reason. No trace tasks, so line 4 does not apply; arm 2's
  line 4 result is carried into the report.
- Line 5 compares against this arm's own base, on the tasks where base and
  base2 agree within one correct run, as 11a says.
- Reported, not judged: runs whose result carried the refused note, and the
  refused-call count per run.

Nothing in this section changes arm 2's verdict: no mode is a candidate
default, and the setting stays off. This arm asks whether, with refusals said
out loud and a ceiling that does not truncate a 121-call script, a mode clears
lines 1, 3 and 5 on the tasks arm 2 could not measure cleanly.

### 12.1 Pass 1: arm 3, and the grade of the audit

Identity: tree `arm3-b5261d55c8d9`, tasks `64d0d1a778244982`, frozen scorer
`af14e77a77d0f2f5`, rescoring scorer `score_v3.py` `68072af3bbb5f916` with
fixtures `c2862664c7c15110`. The fix under test is the refusal note and the 5x
and 20x ceilings, dated in section 11.

Integrity: 75 of 76 rows valid, one void (base M1 run 1, cancelled, reason
string wrong per 11b). Every slot filled once. Row turns and tokens match my
own recount of the session files. All five arms ran the tree they were meant
to.

| | base | base2 | cm-on | cm-mixed | cm-only |
|---|---|---|---|---|---|
| tokens, sum of task medians | 792,846 | 716,531 | 356,315 | 285,509 | 362,157 |
| turns | 24 | 24 | 19 | 24 | 28 |
| correct, frozen scorer (ANSWER line) | 13 | 13 | 15 | 14 | 15 |
| correct, verified | 15 | 15 | 15 | 15 | 15 |

Context, two readings that agree: the child's final request (base 31,555,
base2 28,607, cm-on 26,502, cm-mixed 14,377, cm-only 17,448) and its delta
over the first request (base 23,736, cm-mixed 9,747, cm-only 11,093). The
parent's context was not captured in this pass.

Scorer accuracy: 5 false fails, 0 false passes, all five read and confirmed
correct. The rescoring scorer agrees on all 75. Its limit is stated: it was
fitted on these 75 answers in three rounds, so it codifies the read rather than
replacing it, and the durable fix is a fixed answer form in the task, which
belongs to the standing eval's task file.

Section 11 lines: line 1 passes for all three modes (45%, 36%, 46% of base).
Line 3 passes for all three. Line 5 passes for all three on verified facts.
Line 2 fails for cm-only: 28 turns against base's 24, base2 also 24, so the
gap is 0. cm-on 19 and cm-mixed 24 pass. The failure is M1 alone, whose turns
are 13, 14, 9, 15, 4 against base's 8, 8, 10, 10, 10: only-mode pays turns
for a 121-file sweep it can only do in scripts.

Causes of wrong answers: none. The only harness finding is cm-only's M1 turn
cost, which is a property of the mode, not a defect.

What changed this pass: nothing in the code. Two records: the 11b void reason
string, and the task defect that M2 and M3 do not say whether the defining file
counts (26 of 50 answers hedge; the scorer allows either, so no score effect).
The task wording is a change to the task file for the next pass.

Correction (2026-12-09, Claude): the output-cap counts in his audit were
overstated, because his detector matched the word "truncated" in the scripts'
own output. On the guard's own marker the scripts cut at the cap are cm-on 4 of
35, cm-mixed 13 of 112, cm-only 16 of 131, about 12% in each arm, and there is
no clear turn cost. Arm 2's counts (5, 20, 42) have the same over-count. The
verdicts are unaffected; the limits paragraph in the report uses the corrected
numbers.

## 12. The accuracy loop after arm 3 (dated 2026-12-08, before arm 3's last row)

Jacob's instruction: run the eval until accuracy holds. A mode may not be
chosen for tokens at the cost of accuracy, and the decision he wants at the end
is cm-mixed against cm-only. This section adds steps after an arm; it changes
nothing in how an arm runs or is judged under section 11.

### After every pass, in this order

1. **Scorer accuracy (Claude).** Every run the scorer marks wrong is read
   against its expect and the ANSWER line, plus a sample of ten it marks right.
   False fails, false passes and their causes are recorded. A scorer or expect
   error is fixed with a fixture and a dated line, and the pass is rescored by
   the fixed scorer beside the frozen score. That gives the **verified**
   column.
2. **Arm accuracy (both).** Verified-correct runs per task and in total, per
   arm. Every verified-wrong answer on cm-mixed or cm-only gets a cause read
   from its session file: harness (guard, layout, brief, output cap) or the
   model making an error base also makes.
3. **Record.** One table per pass in this file: scored, verified, causes, and
   what was changed, with the pass's tree hash, task checksum and scorer
   checksum.

### Fix and rerun

A pass is not good enough when cm-mixed or cm-only has fewer verified-correct
runs than base in total, or two or more fewer on any task, or any wrong answer
whose cause is the harness. One run fewer on one task while base2 is also one
fewer is the controls' own spread; Claude reads it that way and Jacob can
tighten it.

A rerun is the same tasks on a new frozen copy with only the fix in it, five
arms so the controls run again, one fix a pass where possible.

### Stop

Both modes clear the bar in one pass, or a wrong answer has a cause that cannot
be fixed from an extension (the model, the provider, the machine). Then both go
to Jacob with the table of every pass, and he decides between cm-mixed and
cm-only.

## 13. Pass 2: the trace tasks on the fixed tree (dated 2026-12-09, before its first row)

The tree is `b5261d55c8d99b60` (frozen `trees/tree-arm3.tar.gz`), the same code
arm 3 measured. The tasks are T1, T2 and T3 of `tasks.json` (`7cc67a0a`), with
T1's expect dropping `add` per 9g. The arms are the five of arm 3, five runs
each, 75 runs, driven interleaved from the new home into
`work/codemode/results-pass2.jsonl`.

What is different from arm 2, and why the pass is worth running:

- The code under test carries the refusal note and the 5x/20x ceilings (11),
  which is the defect that cost the codemode arms M1 in arm 2. Traces exercise
  long dependent chains, where a silently refused call is the same failure.
- T1's expect is corrected (9g), so the pass can say whether mixed under-reads
  on traces, which arm 2 could not.
- The scorer is `score_v3`, and the scored text is the whole report for a
  trace task (`scored: {"trace": "report"}` in eval.json), per 11a.

Judging follows section 11 with one addition: a task carries a facts line only
when this pass's base and base2 are within one correct run of each other on it
(11a's rule, now in eval.json as `judge_task_only_if_controls_within`).

**The lines, dated 2026-12-09 before the first row (13a).** This pass has trace
tasks only, so section 10's line 4 applies as written: trace tokens and turns
each at most 110% of base, or at most base plus the control gap if that is
larger. Line 5 is facts, and it is judged on the trace tasks here. Lines 1 to 3
are mechanical and do not apply to this pass; their arm-3 result stands as pass
1 and is not rescored. An earlier draft of this section called line 4 "trace
facts", which is not what section 10 says and not what the audit judges; the
lines above are the ones to read.

Section 12's loop applies: verified accuracy first, the scorer checked against
the answers, then the token and turn lines, then the decision between cm-mixed
and cm-only.

## 14. Pass 3: the trace tasks, contained (dated 2026-12-09, before its first row)

Pass 2 measured the right thing and could not be trusted: 20 of 75 runs named a
path outside their run directory, and three of them read the eval's own data
(one `grep` on `tasks.json`, one `ls expect`, and two that saw it in a grep's
results). The bench had the run directories inside itself, so the eval's tasks,
expects and baselines sat a walk away from every run. The audit found it; the
rows were not judged.

What changes for pass 3, and nothing else:

- **The run is confined by sandbox-exec.** `sandbox` in eval.json wraps the
  `pig` process in a generated profile, closed by root (/Users, /Volumes, /tmp,
  /private/tmp, /var/folders, /private/var/folders) and opened by path: the
  run's own directory, its session slot (write), its agent directory, its
  tree (read), `~/.local/bin`, and from `~/.pig` only what the SDK and the
  docs need: `state/pigsdk`, `cache/cells`, `cache/ext`, `cache/toolchains`,
  the three lock files at the top of `cache/`, `docs` and `toolchains`.
  `~/go/pkg/mod` and `~/Library/Caches/go-build` (the cell build's module and
  build caches), `/tmp/pig-<uid>` (PiG's harness sockets), the system paths,
  and one private temp directory per run. Network is localhost only, because
  the model is local. `~/.pig/agent` is not open, and the provider key is
  resolved outside the sandbox and passed in the environment, so no file
  holding it is readable from inside (dated 2026-12-09: the narrowed `~/.pig`
  list, `~/.omlx` gone, the Go caches still open until a warm-up step exists). The void rule
  stays as the check that the confinement held. The gate was
  `python3 -m pigbench.sandboxcheck` printing "the wall holds" on a
  runner-generated profile, and one base and one cm-mixed smoke run ok and
  correct with no outside calls; both passed on 2026-12-09, and `check.sh`
  runs the probe from then on.
- **The run directory is outside the repository.** Each run works in
  `<temp>/pigbench-runs/codemode/<arm>-<task>-<run>/repo`, where its only
  neighbours are other runs' copies of the same corpus. Sessions, agent
  directories and trees stay under the bench's `work/`.
- **`contained.allow` is empty** and a run that names any path outside its own
  directory is void, with the paths recorded on the row. Reported per arm and
  task in the pass's table.
- **The prompt gains one sentence, the same for every arm**: "The repository is
  the current directory; read inside it only." It is in `neutral_line`, dated
  here, and it is the same text for base and codemode arms.
- **The scorer is v4**: strict trace order from the ANSWER line. v3 passed
  cm-mixed T3 2's out-of-order answer (a false pass; corrected 2026-12-09,
  this line said v3 failed it) and v4 fails it. v4 in turn fails four T2
  answers written in backwards prose, which the read corrects; section 12's
  scorer check covers that before any line is read.
- **A slot that exhausts its retries is reported missing**, not skipped
  silently: the driver prints every missing slot at the end.

Everything else is pass 2's rules: the tree `b5261d55c8d99b60`, the tasks
`7cc67a0a` with T1's expect without `add`, five arms, five runs, 75 slots,
lines as 13a reads them, and section 12's loop for accuracy.

### 14a. The sandbox closed the tools the scouts search with (2026-12-09, during pass 3)

The sandbox shut `~/.pig/agent/bin`, where PiG keeps its own `rg` and `fd`, and
the network is localhost only, so every `grep` and `find` failed with "not
available and could not be downloaded", and `git-read` failed on the xcrun
cache. 13 of 13 sessions in the running pass carry the error. T1's medians went
from 8 turns and 111k tokens in pass 2 to 17.5 turns and 346k, because a scout
without grep reads whole files. The answers stayed right; the measurement did
not. "ok and correct" in the gate did not show it, which is the lesson.

The fix, tested in a copy and not applied while pass 3 runs: copy `rg` and `fd`
from `~/.pig/agent/bin` into the arm's agent directory `bin/`, and put the real
git first on PATH with `DEVELOPER_DIR` set. A base T1 under the fix: 8 turns,
122k tokens, grep and find used, no tool error. The gate gains a line: no tool
result in a smoke run may say "is not available", "could not be downloaded" or
"Operation not permitted" for a path inside the run, and a smoke run's turns
and tokens must sit in pass 2's range for the same task.

Two facts about the tools, dated 2026-12-09 and measured under the profile:
every program a scout's tools run works except `ps`, which is setuid and a
sandboxed process may not exec a setuid binary; no scout in 300 past sessions
called it, and a pass where one does fails the broken-tool check. Rex is
reachable no more: the unix-socket rule is narrowed to the harness sockets
under `/tmp/pig-<uid>`, and `rex whoami` inside the wall answers "operation not
permitted". A probe for it belongs in sandboxcheck.

Pass 3 as it ran is not the trace result. It was stopped on Jacob's word at
14:27 on 2026-12-09 after 14 rows; they are kept as
`results-pass3-nosearch.jsonl` and are not judged. The stopped run before it,
`results-pass3-stopped.jsonl`, had the same defect. Both are records only.

## 12.2 Pass 3, the trace tasks under the sandbox (2026-12-09)

Pass 3 is the first pass whose scouts had the tools the harness gives them:
75 valid rows, one void (cm-mixed T3 4, retried, its script read the SDK folder
the corpus's `go.mod` names), 0 outside calls, 0 broken tools. Tree
`b5261d55c8d9`, tasks `7cc67a0a`, scorer `score_v4`.

| | base | base2 | cm-on | cm-mixed | cm-only |
|---|---|---|---|---|---|
| tokens (sum of task medians) | 494,370 | 546,742 | 553,378 | 446,205 | 455,264 |
| turns | 29 | 30 | 30 | 29 | 29 |
| scorer correct of 15 | 13 | 14 | 14 | 15 | 13 |
| verified correct of 15 | 15 | 15 | 15 | 15 | 14 |

**The five scorer fails are false.** base T1 4, base T2 3, base2 T2 5, cm-on
T2 3 and cm-only T2 2 each name the write first and the chain after it
("written by X, reached from A -> B -> C"). Every expected name is present in
every one of the five, and the chain is in order; the scorer reads first
occurrence, so a sentence that starts at the write fails. Read and checked row
by row. This is the known v4 false fail and the answer form is the fix.

**One is real, and it is the harness's.** cm-only T3 1 leaves out
`runForeground`, `subagent/child.go` and `subagent/pool.go`. The session shows
why: script 2 read `subagent/agent.go` (200 lines) and grepped `pool.go` in one
call, and the output cap cut the middle of it; `runForeground` appears in no
tool result in that session, because it was in the cut part (agent.go:128-135).
The marker told the model the output was cut; it did not read again. So the
answer is wrong because the cap took the middle of a 2,492-token output, which
is a harness cause under section 12.

**The lines.** Control gap on the medians: 52,372 tokens, 1 turn.

- cm-on: 1.119 of base, above both 110% and base plus the gap (546,742 against
  553,378). Fails line 4 by 6,636 tokens, 1.2%. Base2 is 13% above base on
  this pass, so the line's own noise band nearly swallows the failure; the rule
  is the rule and it fails.
- cm-mixed: 0.903, passes every line, 15 of 15 verified.
- cm-only: 0.921, passes every line, and fails the section 12 accuracy bar on
  the one harness-caused wrong answer above.

Section 12 therefore says: no mode passes yet. cm-mixed is the only one with
both the lines and the accuracy, and cm-only's single failure is the output
cap taking the middle of a script's output, which is a fixable harness cause —
optimization 2 of the three deferred ones, reopened by this row.

## 14b. Pass 4: T3 only, on the tree with the mixed brief and the line-keeping cut (2026-12-09, before its first row)

Two changes after pass 3, both in `subagent/codemode.go`: a mixed child's brief
now says when a script is worth it (three or more calls in one go, or a filter
that shows less than the tools return), and a cut script output keeps whole
lines from the start and names what it dropped ("Shown: output lines 1-K of N.
Dropped: lines K+1-N.").

The tree is frozen as `tree-arm6` (`arm6-7288f0ac8abf`). Three earlier freezes
of this pass are records: `tree-arm4` (`arm4-32b702e64df4`) held the first
wording of the mixed brief, `tree-arm5` (`arm5-c67c3565314b`) the second,
rejected one; the third correction at 17:54 begins "When one read, grep, find
or ls call is all you need, make it directly, never through a script." The
stopped runs are `results-pass4-T3-oldbrief.jsonl` (3 rows) and
`results-pass4-T3-brief2.jsonl` (2 rows), neither judged. The cut code is the
same in every tree of this pass; the live check below was made on arm 4 and
holds for arm 6. The pass is T3 only, five arms, five runs, into
`work/codemode/results-pass4-T3.jsonl`, compared with pass 3's T3 rows: same
corpus, same sandbox, same scorer, same lines as 13a.

What is read, written before any number:

- cm-mixed's T3 turns and tokens against base in this pass.
- Scripts per run and calls per script in cm-mixed, against pass 3's 28 scripts
  at 1.2 calls each.
- Cut scripts followed by a re-read of the same file in the same run.
- Verified correct: no fewer than base, no harness-caused miss.

A cut-script live check before the pass: a mixed scout asked to print 400 lines
of `subagent/pool.go` got a script result whose head is whole numbered lines
and whose end says "Shown: output lines 1-241 of 403. Dropped: lines 242-403",
with no middle cut and no `<console_output>` wrapper. The model read the
marker, said which lines it had, and named the offset to continue from.

## 14c. Pass 4 stopped for a sixth arm (2026-12-09)

The five-arm run on arm 6 was stopped at 16 rows, all arm6-7288f0ac8abf: three
complete runs of every arm and one cancelled base row. Kept as
`results-pass4-T3-fivearms.jsonl`, not judged. Jacob asked for a sixth arm,
`subagents.codemode: "mixed-recipe"` (mixed plus one sentence teaching one
script pattern), with cm-mixed untouched, so the pass restarts with six arms on
a new tree once the code is in and Claude's frozen criteria arrive.

## 15. Pass 5: six arms, the recipe sentence against mixed (2026-12-09, frozen before the first row)

Six arms: base, base2, cm-on, cm-mixed, cm-only, cm-recipe. Tree arm 7
(`arm7-502935051ce2`), tasks T3 first, then T1, T2, M1, M2, M3, five runs,
180 slots, one file `work/codemode/results-pass5.jsonl`, same corpus, sandbox,
tasks file and scorer (v4). Existing lines (13, 13a, section 12 bar) apply to
every arm as before.

cm-recipe is `"mixed-recipe"`: mixed plus one brief sentence, unchanged mixed:
"When you need the bodies of functions you can name, do not read whole files or
long ranges to find them: write one script that greps for each function's
declaration line, reads about 40 lines from each match, and prints only those."

The new question, cm-recipe against cm-mixed in the same pass:

1. Trace tasks (T1-T3): cm-recipe's token sum is at most 85% of cm-mixed's.
2. Verified correct: no fewer than cm-mixed in total, not two fewer on any task,
   and no harness-caused wrong answer.
3. Mechanical tasks (M1-M3): cm-recipe's token sum is at most 110% of cm-mixed's.

All three hold: the sentence is folded into "mixed". 2 or 3 fails: it is
removed. Only 1 fails: it is removed (it costs a sentence and buys nothing).

Reported beside these, not judged: turns, wall seconds, scripts per run, calls
per script, scripts that follow the recipe (a grep and reads in one script), cut
scripts and cut-then-re-read, direct reads over 150 lines per run.

Known limit, stated before the rows: five runs per task; one outlier moved a T3
sum by a quarter in pass 3, so medians are reported with the sums.

Gate, all passed before the start: sandboxcheck and check.sh pass; one cm-recipe
T3 smoke run ok with no broken tool and no outside call (7 of 7 facts, 18 turns,
2 scripts, 0 cut, 0 refused, 0 outside); the prompt check below.

Prompt check, read from the sessions: a cm-recipe child's system prompt carries
both sentences (the mixed one and the recipe one); a cm-mixed child's carries
the mixed one and not the recipe. Both confirmed on this tree.

## 15a. Pass 5 stopped for two more arms (2026-12-09)

Stopped at 11 rows, all on arm 7: nine ok, one void (cm-on T3 read outside its
run directory, `ls` of the Go module cache) and one cancelled. Kept as
`results-pass5-sixarms.jsonl`, not judged. Jacob asked for two more arms,
`mixed-batch` (mixed plus a sentence telling the child to send every call whose
arguments it already knows in the same turn) and `mixed-recipe-batch`, so the
pass restarts with eight arms on a new tree once the code and the frozen
criteria arrive. cm-mixed and cm-recipe are unchanged.

## 16. Pass 6: eight arms, the batch sentence and both sentences against mixed (2026-12-09, frozen before the first row)

Arms (8): base, base2, cm-on, cm-mixed, cm-only, cm-recipe ("mixed-recipe"),
cm-batch ("mixed-batch"), cm-both ("mixed-recipe-batch"). Tree arm 8
(`arm8-da3120e56d04`), tasks T3 first, then T1, T2, M1, M2, M3, five runs, 240
slots, one file `work/codemode/results-pass6.jsonl`, same corpus, sandbox,
tasks file and scorer (v4). Sections 12, 13 and 13a apply to every arm as
before.

The batch sentence: "In each turn, send every tool call whose arguments you
already know. Do not wait for a result that your next call does not depend on."
The recipe sentence is section 15's, unchanged; "mixed" is unchanged.

Each variation is judged against cm-mixed in the same pass.

**A, accuracy, the same for all three:** no fewer verified-correct answers than
cm-mixed in total, not two fewer on any task, no harness-caused wrong answer.

**cm-recipe** (section 15, unchanged): R1 trace token sum <= 85% of cm-mixed's;
R3 mechanical token sum <= 110% of cm-mixed's; and A.

**cm-batch:** B1 turn sum over all six tasks <= 85% of cm-mixed's; B2 token sum
over all six tasks <= 100% of cm-mixed's; and A.

**cm-both:** judged on R1, R3, B1, B2 and A together. It is the recommended
form only if it meets all five; otherwise whichever single variation met its own
lines is, and if neither did, mixed stays as it is.

A sentence that fails its lines is removed from the code after the pass.

Reported, not judged: wall seconds, medians beside sums, calls per turn,
`pigbench.batch`'s "known" and "mergeable" per arm, scripts per run, calls per
script, scripts following the recipe, cut scripts and cut-then-re-read, direct
reads over 150 lines per run.

Known limits, stated before the rows: five runs per task (one outlier moved a T3
sum by a quarter in pass 3); the batch sentence is tested in mixed mode only, so
this pass says nothing about base mode with it.

Gate, all passed before the start: check.sh and sandboxcheck pass; one T3 smoke
run per new arm ok, no broken tool, no outside call (cm-batch 16 turns, 0
scripts, 7 of 7 facts; cm-both 14 turns, 9 scripts, 2 cut, 7 of 7 facts); and
the prompt check, read from the sessions: cm-mixed's child prompt has the mixed
sentence only, cm-recipe's the mixed and the recipe, cm-batch's the mixed and
the batch and not the recipe, cm-both's all three with the recipe before the
batch.

## 16a. Pass 6 result: all three variations fail, mixed stays (2026-12-10)

240 valid rows, one void (cm-both M3 1, a mistyped run-directory path with an
underscore; nothing outside was read), one tree `arm8-da3120e56d04`, 48 arm-task
cells at five runs each, no outside call in any valid row. Sums of child tokens
and turns over the six tasks:

| arm | tokens | % of cm-mixed | turns | % of cm-mixed | verified |
|---|---|---|---|---|---|
| base | 5,878,339 | 150.5% | 245 | 89.7% | 30 |
| base2 | 6,293,545 | 161.1% | 270 | 98.9% | 29 |
| cm-on | 5,125,192 | 131.2% | 249 | 91.2% | 30 |
| cm-mixed | 3,906,136 | 100.0% | 273 | 100.0% | 30 |
| cm-only | 3,687,609 | 94.4% | 258 | 94.5% | 30 |
| cm-recipe | 3,663,945 | 93.8% | 266 | 97.4% | 30 |
| cm-batch | 3,589,817 | 91.9% | 251 | 91.9% | 30 |
| cm-both | 3,499,595 | 89.6% | 244 | 89.4% | 29 |

Section 16's lines, recomputed from the rows:

- cm-recipe: A passes (30 of 30). R1 trace tokens 78.0% of cm-mixed passes.
  R3 mechanical tokens 122.9% fails. **Fails.**
- cm-batch: A passes. B1 turns 91.9% fails. B2 tokens 91.9% passes. **Fails.**
- cm-both: A fails (29 against 30). R1 92.2% fails. R3 84.8% passes. B1 89.4%
  fails. B2 89.6% passes. **Fails.**

No variation met its lines, so by section 16 mixed stays and both sentences are
removed from the code. The arms `cm-recipe`, `cm-batch` and `cm-both` are out of
eval.json with the values.

Four observations that do not change a verdict, for whoever reads this next:

1. The recipe sentence bought trace tokens (78.0%) and cost mechanical ones
   (122.9%). The batch sentence moved turns the other way: cm-batch had fewer
   trace turns than mixed (129 against 158) and more mechanical turns (122
   against 115), so B1's sum was a wash.
2. The batch sentence did not raise calls per turn: 1.32 against mixed's 1.22,
   and two turns with three or more calls against mixed's none.
3. The controls differ by 21.5% on trace tokens and 10% on turns. cm-mixed
   against base on trace tokens was 95% in pass 3 and 110.7% here. Any gap
   between arms smaller than the controls' own spread is not a finding.
4. cm-both was the cheapest arm on the mechanical tasks (84.8% of mixed) and
   worse than either single sentence on the traces (92.2%). With five runs a
   task that cannot be told apart from noise, and it is moot: the arm failed A
   and B1 as well.

## 17. The void rule for a refused step out, and a pass 3 correction (2026-12-09)

A row is void when the child names a path outside its run directory, whether
the read succeeded or the wall refused it. Same ground as the mistyped path
voided in pass 6 (cm-both M3 1): nothing outside was read either way, and the
rule is about the attempt. The void reason distinguishes the two
("refused outside the run directory"), and the audit prints wall refusals per
arm beside the voids so a probing mode shows as voids and refusals rather than
disappearing into valid rows.

Correction to 12.1: `session.outside_calls` now resolves relative paths with
`..`, and re-reading pass 3 with it finds one row the old rule missed, cm-mixed
T3 run 5: a script ran `tools.find({pattern: "**/sdk/*.go", path: ".."})`,
was not refused, and returned "No files found matching pattern" — an attempt
that read nothing, which is exactly the case the rule covers. Pass 3's
"0 outside calls in 75 valid rows" is therefore stale; under today's rule that
row is a void. Recomputing cm-mixed's T3 median without it moves the arm's
trace share from 0.903 to 0.886, and every line in 12.1 still passes. The row
is left valid as run and this note records why the count changed.

## 18. Pass 7: mixed against the two batch sentences (2026-12-09, frozen before the first row)

Jacob asked why the batch sentence was passed over in pass 6; the audit's
"calls per turn stayed at two" measured turns with three or more calls, which
missed that the sentence moved scouts from one call a turn to two (trace turns
158 to 129 at the same context per turn), and that the trace saving was real
while the mechanical cost came from calls leaving scripts. So the sentence runs
again beside a sharper one.

Three arms: cm-mixed ("mixed"), cm-batch ("mixed-batch", pass 6's sentence word
for word), cm-batch2 ("mixed-batch2": "Do not spend a turn on one call when you
already know the next. Two calls you can already write go in the same turn;
three or more go in one script."). Tree arm 9 (`arm9-5a7ad0f4d5dc`), tasks T1,
T2, T3, M1, M2, M3, twelve runs, 216 slots, one file
`work/codemode/results-pass7.jsonl`, same corpus, sandbox, tasks file and
scorer (v4). Interleaved by round, so a stop leaves equal counts.

Each batch arm is judged against cm-mixed in this pass, per task group:

- **A, accuracy:** no fewer verified-correct answers than cm-mixed in total,
  not two fewer on any task, no harness-caused wrong answer.
- **T, trace:** token sum over T1-T3 at most 90% of cm-mixed's.
- **M, mechanical:** token sum over M1-M3 at most 105% of cm-mixed's.

An arm passes on A, T and M together. If both pass, the one with the lower
six-task token sum is folded into "mixed" and the other removed; if one passes,
that one; if neither, both are removed and mixed stays.

Reported, not judged: turns per group, share of turns with two calls, turns with
three or more, runs of 19 or more turns per arm, direct calls and scripts on the
mechanical tasks, wall seconds, medians beside sums, wall refusals and voids per
arm.

Known limits, stated before the rows: there is no base arm in this pass, so
nothing here is read against plain tools (pass 6 stands for that); twelve runs
is still a small sample, and the trace bar is set where a gain is outside pass
6's control gap in intent, not by proof.

Gate, all passed before the start: check.sh and sandboxcheck pass; one T3 smoke
run per new arm with no broken tool and no outside call (cm-batch 15 turns, 0
scripts, 7 of 7 facts; cm-batch2 16 turns, 0 scripts, 7 of 7 facts); and the
prompt check, read from the sessions: cm-mixed's child prompt has the mixed
sentence only, cm-batch's has the mixed and pass 6's sentence and not the
sharper one, cm-batch2's has the mixed and the sharper one and not pass 6's.
"mixed-recipe" and "mixed-recipe-batch" are refused by the settings reader.

## 18a. Pass 7 result: neither batch sentence passes (2026-12-10)

216 valid rows, three voids (cm-mixed T2 3 a mistyped run path; cm-batch T3 7 a
refused `..`, voided under section 17's wording; cm-batch2 M1 10 a script naming
`~`), one tree `arm9-5a7ad0f4d5dc`, twelve runs a task. Sums, recomputed from
the rows:

| arm | trace tokens | % of cm-mixed | mechanical tokens | % | verified |
|---|---|---|---|---|---|
| cm-mixed | 5,423,570 | 100.0% | 3,001,124 | 100.0% | 71 of 72 |
| cm-batch | 5,185,048 | 95.6% | 3,385,471 | 112.8% | 71 of 72 |
| cm-batch2 | 5,204,933 | 96.0% | 3,169,939 | 105.6% | 71 of 72 |

Section 18: cm-batch passes A, fails T (95.6% against 90%) and M (112.8%
against 105%). cm-batch2 passes A, fails T (96.0%) and M (105.6%). Neither
passes, so by section 18 both sentences are removed and mixed stays.

Ten scorer fails were read: six are the T2 ordering false fail (the answer
names the writer first and walks the path after it), one is cm-mixed M1 2
naming `subagent/runs.go` as "next highest" after the five, and three are real
wrong answers. Of the three, cm-mixed M1 6 is the harness's: a `grep` of the
whole repository returned 626 of the 1,463 non-test `^func ` lines and said so
in a notice the script's own filter dropped, so the model counted a partial
list. cm-batch M1 4 is the model's: the `read_files` truncation notice was in
its own script output ("first 400 of 686 lines") and it ranked on the partial
counts anyway. cm-batch2 M3 3 is the model's: its list of `runs.go` functions
left out two.

The hazard from cm-mixed M1 6 is worth its own line: a tool's limit notice is
lost when a script filters the result. The model asked grep for `^func ` across
the repository, the tool returned 626 of 1,463 non-test matches with its notice
in a bracketed line, the script kept only `path:line:` rows, and the model
counted a partial list and never saw the notice. The fix is the one the
refused-call note already uses: a line in the script's result when a call
inside it returned a limit notice. cm-batch M1 4 is not this: its truncation
notices ("first 400 of 686 lines") were in its own script output and it ranked
on the partial counts anyway.

## 19. The mixed promotion (2026-12-09, Jacob's order)

`subagents.codemode` now defaults to "mixed". The order: "cm-mixed should
become the new base … update our PiG harness to use the newly agreed upon
scout … keep cm-batch, cm-batch2, cm-recipe in the eval test suite for future
tests, drop the rest."

What the promotion rests on: pass 3 (cm-mixed passed every line where cm-only
and cm-on did not; 12.1), pass 6 (the only codemode arm with 30 of 30 verified
and the cheapest on the mechanical tasks; 16a) and pass 7 (the three variants
all failed their lines; 18a). The `mixed-recipe`, `mixed-batch` and
`mixed-batch2` sentences are kept in the code as bench-only values, one map
entry each, and `mixed-recipe-batch` stays refused.

What the base now is: a scout with no `subagents.codemode` setting gets the
mixed layout — codemode declared, the direct tools `read`, `grep`, `find`, `ls`,
`ask` and the rest named in one brief line and reachable only from a script,
the first request under 6,000 tokens. Live checks on this tree: with no setting
the child's first request was 5,170 tokens, 19 tools, codemode declared, the
mixed brief present; with `"off"`, 5 tools and no codemode; with
`"mixed-batch2"`, 5,206 tokens and the mixed brief plus that sentence.

What this changes in eval.json: arms are `base` and `base2` with no settings,
`cm-recipe`, `cm-batch`, `cm-batch2` with their values; `cm-on`, `cm-mixed` and
`cm-only` are gone. The void rules follow the base: every arm must declare
codemode, keep to the mixed direct list, and make a first request under 6,000
tokens; "a control called codemode" is gone, because a control is now a mixed
child.

The lines. `tokens_max_share_of_base: 0.75` was written when base had no
scripts and is retired. From this section a variant is judged against base by
the bars of sections 16 and 18, per group: trace tokens at most 90% of base,
mechanical tokens at most 105%, and section 12's accuracy bar (no fewer
verified than base, not two fewer on a task, no harness-caused wrong answer).
They sit in eval.json as `lines.group_lines`, and `audit.py` reads them
(`token_bar`), raising rather than applying a retired bar when a judged kind has
none. The `judged` lists follow the same reading: both groups are judged on
`tokens`, `facts` and the new `total_correct` (section 12's total clause), and
on nothing else. Turns and `effect_over_control_gaps` are no longer judged: a
bar of 105% of base and "cheaper than base by two control gaps" contradict each
other, and pass 7 showed turns do not track tokens. The third clause of
section 12, a harness-caused wrong answer, is a human read in the audit note.
Checked on pass 6's rows with the old void rules: the 0.90 and 1.05 bars are
read and applied per group, and a bar set to 0.5 fails the arm it should.

`total_correct` counts the scorer's marks, not the verified read: a scorer
false fail can fail an arm on this line alone (pass 6's cm-recipe does, on the
T2 ordering false fail). The verdict is the audit line first and then the human
read, as in passes 6 and 7; a line that fails on a false fail is recorded as
passed on the verified count with the false fail named.

Old passes keep their old arm names: pass 3's "cm-mixed" is the arm that was
promoted, and its "base" is the plain child of the time. A pass from here on
has a different base, so its numbers are not comparable with pass 7's except
through the arms that did not change.

## 20. Pass 8: the baseline for the promoted base (2026-12-10, before the first row)

Jacob's order: "run the baseline pass, then build the promote tool." Two arms,
`base` and `base2`, both with no settings and so both mixed children on arm 10
(`arm10-5d2c0e96f9f5`), six tasks, twelve runs, 144 slots, into
`work/codemode/results-pass8.jsonl`. Started 11:01:40.

No lines are judged: base and base2 are the same configuration, and what this
pass measures is the control gap of the promoted base — tokens, turns and
verified answers between two identical arms on the same tree. That gap is what
a later variant is compared against, and it becomes
`baselines/baseline-arm10.json` once the pass is audited.

## 21. How a pass runs now (2026-12-10)

The isolation work, before any overnight run: a pass is reproducible and
leaves nothing to a live edit.

- **Config snapshot.** `drive.py` copies the four agent config files once into
  `work/<eval>/config-<stamp>/` (0700) and every slot's agent directory is built
  from that copy. The row carries `config_sha`. `auth.json` is removed when a
  pass ends with no slot missing; its hash stays in the snapshot's
  `snapshot.json`.
- **Bench snapshot.** `pigbench/` and the eval's files are copied into
  `work/<eval>/bench-<stamp>/`; the trees the eval names are copied, baselines,
  sessions and unnamed trees are not. Slots run from the snapshot with
  `PIGBENCH_WORK` at the real work directory. Rows carry `bench_sha` and
  `eval_sha`. A resumed pass reuses the first snapshot from `<out>.pass.json`
  and refuses a different arms/tasks/runs set.
- **One pass at a time.** `work/<eval>/.pass.lock`, `flock`, the holder's pid and
  start time inside.
- **A slot that fails is bounded.** The driver counts its own tries; a run that
  times out is killed by process group and writes a void row; a non-zero pig
  exit voids the row; the driver exits 1 with the missing slots on stderr.
- **Headless.** A pass runs under `env -i HOME=… PATH=/usr/bin:/bin` with no
  tty, no keychain and no SSH agent: the provider key is a `!command` in
  models.json read by `/usr/bin/python3`. `run.py` resolves the pig binary once
  at import, because `sandbox-exec` execvp()s the name it is given and a cron
  PATH would not have it. The earlier failure mode was a row saying `status ok`
  with `exit 71`; that row is now void.
- **Kept awake** with `caffeinate -dimsu -w <pid>` on macOS for the pass's life.

What has not changed: the row's measurements. The three hashes are new fields,
the snapshot is a copy, and the two new void rules (timeout, non-zero exit) fire
only on runs that would otherwise have been retried into the same wall.

## 22. Pass 9: eight runs, a screen not a promotion (2026-12-10)

Jacob's order: 8 runs rather than 12 for the overnight job, because 12 runs is
about seven hours. Five arms (base, base2, cm-recipe, cm-batch, cm-batch2), six
tasks, 8 runs, 240 slots, tree arm 10, started under `env -i HOME=… PATH=/usr/bin:/bin`.

- **The bars are section 19's**: trace 0.90 of base, mechanical 1.05 of base, per
  group, judged on `tokens`, `facts` and `total_correct`. Nothing in the bars
  moves because the runs are fewer.
- **This pass is a screen and cannot promote.** `promotion_runs` stays 12; eight
  runs is a reading, not a gate. A pass that cannot promote still answers which
  arm is worth a promotion pass.
- **The base-to-base2 gap at eight runs is the noise floor.** Two controls of the
  same configuration differ by whatever this pass shows; a difference between a
  variant and base smaller than that gap is not a difference. The gap is what
  would justify lowering `promotion_runs` later: if the controls land within a
  few percent at eight runs, eight runs is enough to judge a bar that is tens of
  percent wide, and that measurement is the argument, not a preference.
- **Read the pass the way section 11a reads one**: judged on the ANSWER line for
  the mechanical tasks and on the whole report for the traces, every scorer fail
  read by hand, harness-caused wrong answers recorded as harness.

Started at 15:37 on 2026-12-10, into `work/codemode/results-pass9.jsonl`, log
`work/codemode/pass9.log`. Stopped on Jacob's order at 16:29:51 with 46 rows;
resumed at 00:30 on 2026-12-11 by the same command into the same results file,
so the sidecar keeps one config snapshot and one bench snapshot for every row.
That scheduled resume was cancelled on Jacob's order at 16:35 on 2026-12-10 and
the script removed: pass 9 is **paused at 46 rows, not finished**, with its
sidecar and both snapshots in place, to be resumed on his word.

## 23. The data root, and pass 9 abandoned (2026-12-10)

Pass 9 was abandoned at 46 rows and its results, pass record, log and snapshots
were deleted on Jacob's order: it will be rerun in full, so no part of it is
kept. The 00:30 resume was cancelled and the script removed; the pass is paused
nowhere and continues nowhere.

From 2026-12-10 a pass's files live under a data root outside the bench:
`~/.pigbench/data`, or `PIGBENCH_DATA`, or `data` in `pigbench.json`. Per eval,
`journal/` keeps what a reading needs (results and their pass records, sessions,
frozen trees, pass snapshots, logs) and `scratch/` what a pass rebuilds (agents,
thawed trees, corpus, profiles, the lock and slot pid files). The bench is 504 KB
of code and text. The audits of passes 2 to 8 still name the old
`work/codemode/` paths; the rows and sessions they describe are in the journal
and every row still resolves its session file.

The live check of the new paths found two defects, both fixed and both in this
bench, not in the layout:

- **The sandbox did not allow the harness socket.** pig binds its own socket
  under `TMPDIR`, which is the slot's `tmp`; the profile allowed a bind only
  under `/private/tmp/pig-<uid>`, so every run died at start with
  "listen unix …/tmp/pig-501/…: bind: operation not permitted" and the extension
  host failed to load. `sandbox_profile` now allows outbound and bind for the
  slot's `tmp` as well. A live slot passes.
- **A reused slot could be scored from the run before it.** `parent_scout` and
  `parent_tokens` read the newest `.jsonl` in the slot's sessions, and a slot is
  reused across passes, so a run that wrote no session was read from the last
  pass's. Both now read only files written since the run started. A failed run
  reads nothing and voids; the `stderr_tail` of a pig that exits non-zero is
  kept in the row.

`data` in `pigbench.json` is resolved against the bench root, not the current
directory, so a relative value cannot quietly land somewhere else.

