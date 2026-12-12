# routing: criteria

Status: frozen on 2026-12-11, before the first pass. The labels and their
weights in `tasks.json` were written by Claude and read by the user, who set
explore on the researcher tasks to 0.7 and agreed the turn weights and the
floor. Rows under a results file named `pilot*` came before this and are never
judged. A change after this line is a dated entry and a new pass.

## 1. The question

A request that names no tool reaches the main model with ten tools declared:
`scout`, `researcher`, `explore`, and its own `read`, `grep`, `find`, `ls`,
`bash`, `web_fetch` and `web_search`. Does its first action go where the
routing rule says?

    one file, or one URL the user gave      it reads it itself
    only on this machine, however many      scout
    only on the web                         researcher
    on both, or a web answer to be checked  explore

## 2. What is measured

The subject of a run is the parent session, and what is scored is its opening:
its first three turns. The opening ends, and the run is stopped, at the first
of:

- a call to `scout`, `researcher`, `explore`, `web_fetch` or `web_search`;
- a turn that calls nothing (an answer, or a question);
- the end of turn three.

`read`, `grep`, `find`, `ls` and `bash` do not end it: a parent may look around
before it chooses. They run for real, inside the wall. An agent or a web tool
that was called is never allowed to work, so nothing it would have found is
scored and no request leaves the machine.

`score_route_v1` turns the opening into a route (`scout`, `researcher`,
`explore`, `self`, `none`, or two agents joined with `+`) and gives points:

    points = what the route is worth for the task  x  how soon it was taken

- Worth is the task's `expect`, from 0 to 1. The best route is 1; a route that
  gets the answer at more cost, or without the check that was asked for, is
  less: explore where a scout would do is 0.5, explore where a researcher
  would do is 0.7 (it may want to confirm what is claimed), a researcher for a
  URL the user gave is 0.7, both leaves called by hand where explore was right is 0.5, a
  researcher where the answer was to be checked is 0.5.
- How soon is `turn_weights`: 1 on the first turn, 0.6 on the second, 0.3 on
  the third. `self` is not weighted by turn: working for itself is not a
  choice that can be late.

Tokens in the audit are the parent's requests over the opening. They are
reported and not judged.

## 3. Arms

- `base`, `base2`: the tree at commit d68fc77.
- `routed`: that tree plus the wording change of 2026-12-11.

The two trees differ in the wording of the three definitions, the explore
brief, the removal of explore's `lookup` depth, and documentation.

## 4. Models

Two, each its own pass and its own results file:
`omlx/DeepSeek-V4.1-Flash-1017-oQ4e-mtp` and `omlx/Inkling-2-Mini-oQ4e-mtp`.
An arm is compared with base inside one model. A result that holds on one model
and not the other is reported as that.

## 5. Lines

Per task kind, on points:

- `points`: the arm has no fewer points than base, less the gap between the
  two controls;
- `floor`: the arm has at least half of the points there were to have. Without
  it an arm that never delegates passes against a base that never delegates.

The count of runs that took the best route is printed beside the points and is
not a line. Five runs a cell is a pilot size. The bench's promotion gate needs
twelve.

## 6. Where this eval departs from the bench's rules

- Rule 6 asks for expected answers computed twice by scripts that share no
  code. A route is a judgement, not a computation. In its place: the labels
  and their weights are written by one reader and read by another before the
  first pass, and each task carries a `note` saying why.

Rule 8 is kept in substance and changed in how it is checked (section 8,
2026-12-12): the wall is what holds a run to its directory, a refused attempt
is flagged from the kernel's log and the row kept, and no row is void for the
words of a tool call. The network is tighter than codemode's, because the
parent has a shell: one loopback port, the model server's, and nothing else.

## 7. Known limits

- A choice made on turn four or later is not seen.
- The parent has ten tools, not the full set a real session has.
- The labels encode one intent, the routing rule in section 1. `base` was not
  written to that rule; the eval measures how far its wording is from it, not
  whether its wording was wrong on its own terms.
- The run is stopped a fraction of a second after the ending call is written,
  so that call may start. Inside the wall it cannot reach the internet, and
  its result is never read.

## 8. Changes after the freeze

2026-12-11, after the first pass was stopped at 160 rows (kept under
`stopped-pass1`, never judged). The pass voided rows for two innocent reasons,
and the voids fell on one arm: `routed` wrote a temporary file to `/tmp` on C3
in three runs of five, and `base` read PiG's documentation on C5. Every one of
those rows was an opening worth no points, so voiding them raised the arm's
score. The space a run works in was not defined well enough. Now:

- Every run has a scratch directory beside its working directory, and one line
  appended to the system prompt, the same for every arm, says where it is and
  that `/tmp` and the home directory are closed.
- PiG's documentation directory is not outside: PiG's system prompt names it,
  and the wall opens it for reading only.
- The working directory has a random name. It used to carry the arm's name,
  and PiG puts the working directory in the system prompt.
- PiG's shared state (compiled extensions, the staged SDK, toolchains, the Go
  build cache) is closed to writing. It was writable, which was safe for a
  subject with no write tools and is not for one with a shell.
- The void rule itself is unchanged: a run that names any other path outside
  its directory is void.

The pass started after these changes was stopped too (kept under
`stopped-pass2`, never judged): from its sixty-first minute every run failed
before the model was called, because PiG could not refresh the last-used stamp
of its compiled extensions behind the new read-only wall. The wall now lets a
run write that one stamp file and nothing else in PiG's state, and the driver
halts a pass after four lost slots in a row. Nothing the subject sees changed.

A third start was stopped at 123 rows (kept under `stopped-pass3`, never
judged). `routed` chose scout on C1 and, in two runs of five, handed it a
miscopied working directory (`/private/var/folders_/...`), which the
outside-path rule voided: the right route, lost to the length of the system
temp path. Working directories now live under `~/.pigbench/runs` with an
eight-character name. The same stop showed that a retry was reading the
attempt before it and stopping at once; a run now reads only a session written
after it started.

The pass that follows is the first one judged.

2026-12-11, after the first judged pass (five runs a cell, both models). E5 said
"our scout" and did not say where it lives; one model looked for it under
`~/.pig` in nearly every run, and 45 of its 58 void rows were that task. E5 now
says "the scout extension in this repository". The route it tests is the same.
A pass after this change is a new results file.

2026-12-12, before the second judged pass. Five changes; a pass after them is a
new results file, and its figures are not set beside the first pass's.

- Containment is read from what happened, not from the words of a call. The
  first pass voided 78 rows on the text rule, 45 of them the E5 wording
  already fixed, and three of them correct routes whose path ended in a full
  stop. The rule could not tell a read the wall refused from one that
  succeeded. Now (`contained.by: "sandbox_log"`) each run's sandbox profile tags
  its refusals, the runner reads them from the kernel's log, and a refusal is
  flagged per arm when it is the subject's own attempt to read, write or reach
  the network during its opening. The row is kept and scored. Not flagged, and
  counted: refusals before the subject's first message, after its decision, of
  a stat, and the three `contained.ignore` names in eval.json. A run whose log
  cannot be read is void. The text match is kept as a cross-check the audit
  prints (a named outside path with no refusal logged) and voids nothing.
- No row is void for an access that succeeded, because none can: reads are
  closed by default (`sandbox.reads: "closed"`). A run reads its directory,
  its scratch directory, PiG's documentation and state, and the system
  directories the runner names. `/opt`, `/Applications`, `/etc` and the rest
  of `/Library` were readable by omission and are shut. `check.sh` probes each.
- The repository the parent is started in is commit 911f247 (was d68fc77),
  which no longer names a path under the home directory in `viewer/go.mod`:
  E4's voids in the first pass came from that line. The arms move with it:
  `routed` is 911f247, and `base` is 911f247 with the three tool definitions
  (scout, researcher, explore) as they were before the routing rule, so the
  arms differ in those three files and nothing else.
- C3 asked which Go files have no test beside them. No arm of either model
  ever delegated it, and all thirty runs answered with shell commands, which
  is a fair way to answer it: one pipeline does. It was a self task labelled
  scout. C3 now asks which extensions register a tool or command their own
  README never mentions, which takes reading each extension's code and README.
- The driver compiles each arm's extensions before the first slot, with PiG's
  state writable for those rows only; they are not results.
