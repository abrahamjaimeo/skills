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
- Reviewers: mid tier at least, and never the worker's model. Second review of a module: top tier.
- A missing vendor is normal. With only Claude available, route across haiku, sonnet and opus and keep the reviewer on a different one.
- `python3 $CO/models.py probe --write <ledger>/MODELS.md` asks each vendor CLI to answer and sets Enabled on its rows. Run it when the ledger is created and again when a vendor call fails. `ledger.py status` lists `models_enabled` and `models_disabled`.

A vendor that offers several models (for example `agy`, whose `agy models` lists Gemini models with an effort suffix) gets one row per model you use. You choose the model and effort for each task from its size and complexity; do not ask the manager. Add a row before using a model that has none.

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
- `--review` is for reviewers. They must run tests, builds and the app, which read-only modes block, so they get write access to a **disposable** worktree at the task's commit. Whatever a reviewer changes there is thrown away. Only codex's write mode is known to run shell commands inside its sandbox; gemini and cursor-agent may still block them. agy runs them in `--write` and `--review` runs (allowed for that run only), not confined to the worktree. A reviewer that must run tests goes to a Claude subagent, codex or agy, and a reviewer that could not run something says "not verified" instead of trusting the worker's pasted output.
- A read-only agy run cannot run commands, reads only files inside `--cwd` and may not be able to list a folder. Name the files in the brief, paste what lies outside, and send a scout that needs `git log` or a test elsewhere.
- A vendor with no read-only mode (cursor-agent) is refused for read-only work. Do not pass `--allow-unsandboxed` unless the manager approved it for this project.
- The command prints JSON with `exit_code`, `output_file` and `timed_out`. Read the output file; a non-zero exit is a failed run, not a result. A run that exits without a reply counts as failed too; `<output_file>.err` says why.
- Run long calls in the background and continue with other tasks.

## The brief

An agent starts empty and reads one page: its own task's section of the ledger. You write only the context; the ledger adds the criteria, the findings to fix, the limits and the reply format.

```bash
python3 $CO/ledger.py context T-014 "Goal: ... Files: ... Ruled out: ..."   # replaces the section
python3 $CO/ledger.py brief T-014                                          # the worker's page
python3 $CO/ledger.py brief T-014 --for reviewer                           # the reviewer's page
```

The context is at most 2000 characters, and the ledger refuses more. It says:

- **Goal**: what must be true at the end, in one or two sentences.
- **Files**: what to change, and the exact places to read ("spec.md section 3", "commit abc1234"). Point; do not copy.
- **Ruled out**: what was tried or decided against.
- **Off limits**: files another agent is changing.

Leave out the plan, the other tasks, the history and anything the agent does not need. If it needs more, the task is too big: split it.

**Send it without reading it.** You wrote it, so do not print it into your own conversation:

- **Claude subagent**: the whole prompt is "Run `python3 <absolute path of $CO>/ledger.py --root <absolute path of the ledger> brief T-014` and do what it says", plus its worktree path. `--root` is required, because inside a worktree the default points at a different ledger. Start the Agent tool's `description` with the task id ("T-014 build", "T-014 review"): the trace groups by it.
- **Other vendors**: `python3 $CO/ledger.py brief T-014 > <scratch folder>/T-014.md`, then `models.py run --brief` with that file. Its name is the label in the trace.
- **Scouts, voters and sweep reviewers** have no task. Put the one question, the exact places to look and "answer in at most 10 lines" in the prompt, and nothing else.

**Use the leanest agent type.** What an agent loads before it starts is paid again on every step, and a general agent with every tool loads several times more than one with a short tool list. Use `coordinator-worker` for workers and reviewers and `coordinator-reader` for scouts if the Agent tool lists them, also as `coordinator:coordinator-worker` and `coordinator:coordinator-reader` in a plugin install (see "Lean agents" in the README). If not, take the type with the fewest tools that can do the job. A task that needs a connector or a browser tool takes a type that has it.

## Limits

An agent stops at `max_agent_steps` tool calls or `max_agent_minutes` minutes, both in `PROJECT.md`. Its page tells it so. `models.py run` kills a vendor run at `--timeout` (default 900 seconds); keep it in line with `max_agent_minutes`.

A module coordinator has its own limit, `max_coordinator_steps` (default 80), and hands over to a fresh one when it gets there: see `modules.md`.

An agent past its limits, or quiet for that long, is not going to get cheaper. Stop it, look at what it committed, and split the rest into new tasks. Do not wait for it and do not send it more messages.

## Handle the reply

| Status | You do |
|---|---|
| DONE | `ledger.py evidence`, move to `in-review`, send to a reviewer |
| DONE_WITH_CONCERNS | Same, and log each concern as a gap or pass it to the reviewer |
| NEEDS_CONTEXT | Answer from the ledger, a scout or your own ruling, add it to the context, then send a fresh agent. Ask the manager only about the goal of the approved work, never how or whether to close a gap |
| BLOCKED | Decide: unblock, re-scope, or park (`ledger.py move ID parked --note ...`) and tell the manager. A gap's fix task: see "Request changes" in `review-and-gaps.md` |
| TOO_BIG | Keep the commits. Narrow this task to what is finished, open tasks for what is left, and send each to a fresh agent |

Anything the worker noticed outside its scope becomes a gap (`ledger.py add gap --raised-by T-014 ...`). Do not let it ride along in the task.

## Worktrees and integration

You do not edit, commit or merge. Workers do, in this order:

1. **One worktree per writing task**, on its own branch (`git worktree add ../wt-T-014 -b task/T-014`). Creating a worktree is setup, not hands-on work; you may run it or include it in the brief. Claude subagents get one with the Agent tool's worktree isolation.
2. **The worker commits** on its task branch before replying. Its reply names the commit range. Files it must hand over (screenshots) are saved inside the worktree; you copy screenshots into the report folder afterwards.
3. **The reviewer** gets its page (`brief T-014 --for reviewer`) and the commit range, in its own disposable worktree checked out at that commit.
4. **After a pass**, an integration worker (mid tier) merges the task branches into the working branch the manager named, resolves conflicts, and runs the project's verify commands from `PROJECT.md`. Its evidence is the verify output. A failed verify after merging is a critical gap.
5. Nobody pushes, and nobody merges into a shared branch. That stays with the manager.

A single small task may skip the separate integration worker: the same worker merges its own reviewed branch and runs verify.
