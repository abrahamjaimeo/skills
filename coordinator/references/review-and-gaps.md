# Review and gap closing

> `$CO` below means the `scripts/` folder of this skill, as an absolute path (see `SKILL.md`). Run every command from the project folder.

## Acceptance criteria come first

Write them when you create the task, before any work. Each criterion is checkable by a command or an observation, and names the evidence that proves it.

Good: "`npm test -- notes` passes, including a test where another user's note returns 404."
Weak: "Notes work correctly and are secure."

Every task that changes behaviour carries a testing criterion (see the ratchet below). Every task that changes a screen carries a screenshot criterion.

## Review one task

Agents praise their own work. A separate, skeptical reviewer is the only check that holds, so the worker's "done" is a claim, not a result.

1. Record the worker's evidence: `ledger.py evidence T-014 "..."`, then `ledger.py move T-014 in-review`.
2. Send a reviewer on a **different model** (mid tier or higher, and never a model that worked on this task before) its page (`ledger.py brief T-014 --for reviewer`) and the commit range, in a disposable worktree where it can run things (`--review`, see `routing.md`). Ask for: pass or fail **per criterion** with evidence, plus anything wrong outside the criteria. The reviewer re-runs the commands; it does not take the worker's output on trust. For a screen, it drives the running app with Playwright and looks.
3. Do not pre-judge. Do not tell the reviewer what you expect to find.
4. Record the verdict: `ledger.py review T-014 --by sonnet --verdict pass|changes --notes "..."`.
5. `pass` → `ledger.py move T-014 done`. `changes` → send the findings back.

The reviewer's answer is a verdict, good or not good, with the failed criteria when it is not. Do not ask for an essay.

## One review per task, one more per module

By default each task gets **one** review, by one model that fits the task: mid tier for small and mid tasks, top tier for top ones. A second look happens once per finished module, not per task. Fifteen tasks in three modules take 15 + 3 reviews instead of 30.

`second_review` in `PROJECT.md` sets it, and the manager may change it:

| Value | Second review |
|---|---|
| `module` (default) | One per module when all its tasks are done and at least two were built |
| `task` | A second reviewer on every task at tier top |
| `off` | None, except for critical tasks |

**Critical tasks** get their own second review at once, on a different model, whatever the setting. Mark one with `--critical yes` (or `ledger.py set T-014 critical=yes`) when a mistake would lose or leak data, move money, open access, or break everything that depends on it. Give the reason in the report. Do not mark a task critical because it is big. Tasks scored above 85 always get two reviews. Only the manager can take the mark away.

**The module review.** Give every task a `--module` when you add it. `ledger.py status` lists `modules_to_review`. Then:

1. Send a reviewer, top tier and not a model that built part of it, the page `ledger.py module-brief notes`, the module's path and its commit range, in a disposable worktree.
2. Record it: `ledger.py module-review notes --by opus --verdict pass|changes --notes "..."`.
3. Each problem becomes a gap (`add gap --raised-by T-014`). Its fix gets one review; the module review is not repeated.

`run_trace.py` shows, for the whole project, how many tasks passed the first review and how many second reviews found something the first missed. Use it, not opinion, when you propose changing `second_review`. Under about ten second reviews the numbers say little; say so.

## Request changes

Record the reviewer's findings, verbatim and specific: what is wrong, which criterion, what evidence is missing. `ledger.py brief T-014` then carries the last findings. Send it to a fresh agent in the same worktree; the first agent's long conversation would be re-read on every step. Then review again.

- Rounds 1 and 2: a fresh agent on the same model fixes.
- After two failed rounds (`max_review_rounds` in `PROJECT.md`; the ledger prints `ESCALATE` when you reach it): a fresh worker, one tier up, gets the task. Update it first: `ledger.py set T-014 model=<new>`, and put what the failed rounds ruled out in its context. The earlier model can no longer review this task.
- Each `changes` verdict, and any move back to `todo`, `doing` or `changes-requested`, needs new evidence (`ledger.py evidence`) before the next review can pass.
- A task at tier top cannot be resized into a lower tier to avoid its safeguards or the manager's yes: the ledger asks for `set T-014 size=40 --by manager --note "<their words>"`.
- If that also fails: park the task with a note, and tell the manager what was tried and what you recommend. Do not loop.
- A gap's fix task is different: parking it does not end the gap. Open a new fix task with a different approach or a smaller split, up to the attempt limit under "Gaps". Do not ask what to do.

You never fix the code yourself. If you do, nobody reviews you.

## Gaps

A gap is anything missing or wrong that is not part of the task at hand, old or new. You close all of them without asking ("Close every gap" in `SKILL.md`). Examples: a missing rate limit, an unhandled error, no test for a path, a slow query, a log that leaks data, a doc that no longer matches.

Log it the moment it is raised, by whoever raised it:

```bash
python3 $CO/ledger.py add gap --title "Webhook route has no rate limit" --lens security --severity high --raised-by T-014 --detail "..."
```

| Severity | Meaning | When it is fixed |
|---|---|---|
| critical | Data loss or leak, security hole, broken build, a broken hard rule of the project | Now. Its fix task runs before the remaining tasks. |
| high | A real defect a user or operator would hit | First in the sweep |
| medium | Maintainability, missing test for an edge, weak logging | In the sweep |
| low | Polish | In the sweep, last |

Before a gap's fix task starts, link them and mark it (`fixing` is refused without a linked task): `ledger.py set G-031 fix_task=T-020`, then `ledger.py move G-031 fixing`. A gap closes only with evidence (`ledger.py evidence G-031 ...` then `move G-031 closed`). Only the manager may defer one (`move G-031 deferred --by manager --note ...`), when they say so unprompted. You do not offer it.

**A repeated failure needs a mechanism.** Before fixing a gap, check the ledger's `gaps/` for an earlier one with the same kind of failure (same cause, not the same file), open or closed. From the second occurrence on, the gap closes only when something exists that would catch it next time: a test, a lint rule, an automatic check or a hook. Put it in the fix task's criteria and name it in the gap's evidence. A note to be more careful is not a mechanism.

**Hard limit per gap.** A gap takes at most `max_fix_attempts` different fix tasks (`PROJECT.md`, default 3); the ledger refuses to link another. Then stop trying: if the gap is in `fixing`, move it back with `ledger.py move G-031 open`. Keep the gap `open`, set `"flag": "needs you"` in the report, and write in `note` what was tried and what you recommend. Do not log it again as a new gap. If the budget cap comes first, report it as not closed, with what was tried. Only the manager raises `max_fix_attempts` in `PROJECT.md`, which is also how a stopped gap continues.

## Gap sweeps

When the priority tasks are done and `modules_to_review` is empty, run round 1. Dispatch one reviewer per lens, in parallel, read-only, each on the changed module as a whole (not per task). Give each its lens row from this table and the module's path, nothing else. A module too big for one short run is split by folder:

| Lens | The reviewer checks | Clean when |
|---|---|---|
| testing | Unit, integration and UI tests exist for what changed; coverage number | Three kinds present; coverage not below the last round; every uncovered path in the module is logged as a gap |
| security | Inputs, authorization, secrets, tenant boundaries, the project's hard rules | No open finding of any severity, except blocked or `needs you` ones |
| observability | Errors logged with context, key paths measurable, failures visible | A failure in any key path of the module would be noticed |
| performance | Unbounded queries, N+1, payload size, timings against a baseline if one exists | No regression, and no open finding except blocked or `needs you` ones |
| harness | Verify commands, hooks, runbooks, docs and `ARCHITECTURE.md` match what was built | The next agent can run and check the module unaided |

Add `ux` when a screen changed and `infra` when infrastructure changed.

Each reviewer returns findings as gaps (title, lens, severity, evidence). Log them with `--round N`. Then:

1. Turn open gaps into fix tasks (none for a gap at its attempt limit), highest severity first. Route and review them like any task.
2. Run the next round only on what the fixes changed, with the lenses that found something plus testing. Fixes open new gaps; that is expected.
3. Stop when a round finds nothing new and no gap is open except blocked ones and those at their attempt limit, or at `max_sweep_rounds` in `PROJECT.md` (default 5). At the cap, stop and report as under "Budget" in `SKILL.md`.

"No gaps" cannot be proven, only tested. Report it as "sweep round N found nothing", with the models that looked.

## Testing ratchet

Each iteration on a module adds tests, and coverage only goes up, toward 100%.

- Record the coverage number per sweep round in the ledger (`ledger.py log "coverage notes module 86% -> 93%"`) and state it in the delivery report.
- Three kinds are required for changed behaviour: unit tests for logic, integration tests for routes and data, UI tests (Playwright or the project's equivalent) for key flows.
- Every round that changed code must end with coverage higher than it started, until the module is at 100%. A round where coverage dropped has an open testing gap by definition. A round that changed nothing only has to hold the number.
- Use the project's own verify commands from `PROJECT.md`. If the project has no coverage command, that is a harness gap: log it.

## Screens

When a task touches UI, the brief requires a capture **before** any change and **after**, same viewport, same state, saved as PNG or JPEG inside the worker's worktree. You copy them into the report folder. The delivery report shows them side by side. No capture, no pass.

## Proactive features

During a sweep you may find something missing from the roadmap that matters. Write the case in three lines (what, why it matters, cost) and send it to a council. A feature is new behaviour nobody was promised. A missing test, limit, error path, log or doc is always a gap, never a proposal.

- Autonomy 2: put it in the next proposal report with your recommendation.
- Autonomy 3: a clear council verdict is enough to add the task and build it.
- Either way it is listed in the delivery report as work you proposed.
