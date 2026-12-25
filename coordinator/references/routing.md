# Sizing, routing and briefs

> `$CO` below means the `scripts/` folder of this skill, as an absolute path (see `SKILL.md`). Run every command from the project folder.

## Size every task

Score 0 to 100 and show the score with one line of reasoning. `ledger.py add task --size N` derives the tier.

| Score | Tier | Signals | Typical work |
|---|---|---|---|
| 0–20 | small | One file or read-only, no ambiguity, result checkable mechanically | Find callers, rename, extract data, summarize a log |
| 21–55 | mid | 2 to 5 files, clear spec and tests, contained and reversible | Standard feature, bug with a reproduction, focused review |
| 56–85 | top | Cross-module, ambiguous, external systems, subtle bugs | Design, hard debugging, final review, council chair |
| 86–100 | top + manager | Irreversible or wide blast radius | Schema change, production data, auth. Stop for an explicit yes. |

Go one tier up for any of: the change cannot be undone; it touches auth, money or personal data; no test can check the result; a lower tier already failed twice.

You are the most capable model available, which is exactly why routine work should not run on you or on your tier.

## Pick the model from the registry

`MODELS.md` in the ledger lists the models this project may use, with tier, how to run each, and notes from past runs. Pick the cheapest row in the task's tier. Read the notes first: a model that failed this kind of task here before is not the cheapest choice.

- Only use models listed there with Enabled `yes`. A removed row means the manager forbade it. A row with Enabled `no` is a vendor that did not answer the last probe: do nothing with it, the ledger refuses it.
- Always name the row you picked when you dispatch and in the ledger (`--model codex`, `--model sonnet`). A row whose model is `(default)` means the vendor's own default; use the vendor name. The ledger only accepts names that appear in `MODELS.md`.
- Reviewers: mid tier at least, and never the worker's model. Final review of a module: top tier.
- A missing vendor is normal. With only Claude available, route across haiku, sonnet and opus and keep the reviewer on a different one.
- `python3 $CO/models.py probe --write <ledger>/MODELS.md` asks each vendor CLI to answer and sets Enabled on its rows. Run it when the ledger is created and again when a vendor call fails. `ledger.py status` lists `models_enabled` and `models_disabled`.

After each task, add a dated line under "Notes from past runs" when a model did notably well or badly at a kind of work. This is how routing improves per project.

## Dispatch

**Claude models** run as subagents: the Agent tool with `model` set to the row's model. Send independent tasks in one message so they run in parallel.

**Other vendors** run through their CLI:

```bash
python3 $CO/models.py run --vendor codex --brief /path/brief.md --cwd /path/worktree            # read-only: scouts, voters
python3 $CO/models.py run --vendor codex --brief /path/brief.md --cwd /path/worktree --write    # worker
python3 $CO/models.py run --vendor codex --brief /path/brief.md --cwd /path/review-tree --review # reviewer
```

- Default is read-only: use it for scouts and council voters.
- `--write` is for a worker that must change files. It requires `--cwd`, and refuses the main checkout: point it at a git worktree made for that task.
- `--review` is for reviewers. They must run tests, builds and the app, which read-only modes block, so they get write access to a **disposable** worktree at the task's commit. Whatever a reviewer changes there is thrown away. Only codex's write mode is known to run shell commands inside its sandbox; gemini and cursor-agent may still block them. A reviewer that must run tests goes to a Claude subagent or to codex, and a reviewer that could not run something says "not verified" instead of trusting the worker's pasted output.
- A vendor with no read-only mode (cursor-agent) is refused for read-only work. Do not pass `--allow-unsandboxed` unless the manager approved it for this project.
- The command prints JSON with `exit_code`, `output_file` and `timed_out`. Read the output file; a non-zero exit is a failed run, not a result.
- Run long calls in the background and continue with other tasks.

## The brief

A worker starts with an empty context. The brief is everything it knows. Write it to a file (in the task's folder or the scratchpad) so the same text can go to any vendor and to the reviewer.

```markdown
# T-014 Note sharing

## Goal
One or two sentences: what must be true when you finish.

## Read first
- path/to/spec.md (section 3)
- ledger: tasks/T-014-note-sharing.md, PROJECT.md
- commit abc1234, file lib/notes/share.ts

## Ruled out
What was already tried or decided against, so you do not repeat it.

## Scope
Files you may change. Files you must not touch. You may not start other agents.

## Acceptance criteria
- [ ] Each one checkable by a command or an observation.

## Evidence to return
Exact commands run and their real output, files changed, screenshots if a screen changed.

## Reply format
First line: one of DONE, DONE_WITH_CONCERNS, NEEDS_CONTEXT, BLOCKED.
Then at most 15 lines: what changed, the commit range, evidence, concerns, anything you noticed outside scope.
Write the full report to REPORT.md in your worktree. Say "not verified" for anything you did not check.
```

Point at material; do not retype it. A brief that copies the spec goes stale and hides what you actually want.

## Handle the reply

| Status | You do |
|---|---|
| DONE | `ledger.py evidence`, move to `in-review`, send to a reviewer |
| DONE_WITH_CONCERNS | Same, and log each concern as a gap or pass it to the reviewer |
| NEEDS_CONTEXT | Answer from the ledger, a scout or your own ruling, then resume the same worker. Ask the manager only about the goal of the approved work, never how or whether to close a gap |
| BLOCKED | Decide: unblock, re-scope, or park (`ledger.py move ID parked --note ...`) and tell the manager. A gap's fix task: see "Request changes" in `review-and-gaps.md` |

Anything the worker noticed outside its scope becomes a gap (`ledger.py add gap --raised-by T-014 ...`). Do not let it ride along in the task.

## Worktrees and integration

You do not edit, commit or merge. Workers do, in this order:

1. **One worktree per writing task**, on its own branch (`git worktree add ../wt-T-014 -b task/T-014`). Creating a worktree is setup, not hands-on work; you may run it or include it in the brief. Claude subagents get one with the Agent tool's worktree isolation.
2. **The worker commits** on its task branch before replying. Its reply names the commit range. Files it must hand over (its full report, screenshots) are saved inside the worktree; you copy screenshots into the report folder afterwards.
3. **The reviewer** gets the brief, the task file and the commit range, in its own disposable worktree checked out at that commit.
4. **After a pass**, an integration worker (mid tier) merges the task branches into the working branch the manager named, resolves conflicts, and runs the project's verify commands from `PROJECT.md`. Its evidence is the verify output. A failed verify after merging is a critical gap.
5. Nobody pushes, and nobody merges into a shared branch. That stays with the manager.

A single small task may skip the separate integration worker: the same worker merges its own reviewed branch and runs verify.
