# One coordinator per module

> `$CO` below means the `scripts/` folder of this skill, as an absolute path (see `SKILL.md`). Run every command from the project folder.

A coordinator that runs 20 modules itself fills its context with 20 modules of replies. So the **main coordinator** plans, starts one **module coordinator** per module, and reads one short reply from each. A module coordinator is a coordinator like you: it reads this same skill and uses its own scouts, workers, reviewers and councils. When the modules are finished, one more, the **integration coordinator**, joins them part by part.

## When

Use it when the approved plan has two or more modules with at least two tasks each. Run a module with a single task yourself. With only one module, work as `SKILL.md` says, without module coordinators.

It needs an agent that can start agents: Claude Code 2.1.219 or newer, with `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` at 2 or more (the default is 3). Module coordinators are Claude subagents. Codex, Gemini and Cursor run through their CLI and stay workers and reviewers, which a module coordinator can use as usual.

## You are the main coordinator

### Plan the modules

1. Give every task a `--module`. A module is a part that can be built, tested and reviewed alone.
2. **No file belongs to two modules.** What several modules need (shared types, a schema, a base component) is its own module, and the others depend on it: `--blocked-by` one of its tasks. The ledger refuses to start a module whose dependencies are unfinished.
3. Add the integration as tasks of a module named `integration`, **one task per module**, in the order the modules depend on each other. Each is blocked by the tasks of its module and by the integration task before it:

```bash
python3 $CO/ledger.py add task --title "Integrate notes" --module integration --priority 1 --impact high --size 40 --model sonnet \
  --context "Goal: branch module/notes merged into work/sharing, on top of the parts already in. Files: conflicts only." \
  --criteria "npm test passes on work/sharing after the merge, including the flow from notes to the parts already in" \
  --blocked-by T-004,T-005,T-009
```

4. Write what each module coordinator must know, at most 2000 characters:

```bash
python3 $CO/ledger.py module-context notes "Goal: ... Owns: lib/notes/, tests/notes/. Offers: shareNote(id) for module web. Uses: ... Base: branch module/schema. Budget: 14 runs, 3 sweep rounds. Off limits: ..."
```

Name the goal, the paths it owns, what it offers to and expects from other modules, the branch it starts from, its share of the run budget, and any port or database it has to itself. For `integration`, name the working branch and the module branches.

The proposal report shows the modules, their tasks and how many coordinators will run. The manager approves the plan once.

### Start them

One Agent call per module that can start now, in one message, up to `max_parallel_modules` (`PROJECT.md`, default 4) at a time. Start the next one when one finishes. First put what the finished one says it offers (function names, formats, rulings) in the context of the modules that use it.

- **Type**: `coordinator-module`, or `coordinator:coordinator-module` in a plugin install. Without it, a general type that has the Agent tool.
- **Model**: leave it out, so it runs on yours. It decides and judges like you.
- **Description**: exactly `module notes: coordinate`. The trace finds it by this.
- **Prompt**, and nothing else: "You are the coordinator of module `notes`. Project folder: `<absolute path>`. Read `<skill folder>/SKILL.md` and `<skill folder>/references/modules.md`. Then run `python3 <absolute path of $CO>/ledger.py --root <absolute path of the ledger> module-brief notes --for coordinator` and own that module."

Then leave the module alone: do not start its tasks or its second review yourself, and do not read its agents' work.

### Handle the reply

Check it against `ledger.py status --module notes`, which is the truth when they differ.

| Reply | You do |
|---|---|
| DONE | Every task is `done`, `modules_to_review` is empty, and each open gap is blocked or at its fix limit. If not, start a fresh coordinator for the same module |
| CONTINUE | Start a fresh coordinator for the same module with the same prompt. The ledger holds its state |
| NEEDS_DECISION | Decide, with a council if it needs one, or ask the manager when it is theirs. Put the answer in the module's context, then start a fresh coordinator |
| BLOCKED | Unblock it, or carry its flag to the manager. If it has no Agent tool, run the modules yourself, one after another |

If two coordinators in a row for the same module return CONTINUE and no task was finished between them, stop and find out why before starting a third.

**Flags always reach the manager.** `status` lists `at_fix_limit` for the whole project: gaps that used all their fix attempts. Report each as `needs you`, and each blocked gap with its one action, whether or not the reply named them. A module that ends with a parked task or an open flag does not stop the others.

**A gap for a module that is already finished** goes to integration: `ledger.py set G-004 module=integration`, and name it in that context. If other modules cannot go on without the fix, add its fix task to the finished module instead and start a fresh coordinator there.

If a module ended with a parked task and can be joined without that part, open a new integration task that is not blocked by the parked one, and park the old.

### Integrate by parts

When all the modules are finished, start one coordinator for the module `integration`. Its tasks are already in the ledger. It is a fresh one, not one that built a module. After it replies DONE, write the delivery report. Its Agents view (`references/reports.md`) shows tokens and agents per module, so keep usage out of `stats`.

Only you write reports, `ARCHITECTURE.md`, `PROJECT.md` and `MODELS.md`, with the lessons the replies bring. Only you talk to the manager.

## You coordinate one module

You have everything `SKILL.md` describes, with these differences:

- **Your manager is the main coordinator.** The plan is approved: skip steps 4, 8 and 9 of the loop, model detection, and the `optimize` question. You cannot message it while you work, so what you cannot settle goes in your reply.
- **Your page is your scope.** Follow the manager's rules file as always. You may split your tasks, add tasks the module's goal needs, and close every gap in it; give each `--module <yours>`. A gap in another module you log with that module's name, name in your reply, and leave there.
- **Use `--root` in every ledger command**, and `status --module <yours>` for your state. Others add items to the same ledger: take each new id from the command's output, never guess it.
- **Your agents are the last level.** Start workers and reviewers with the lean types. Never start another module coordinator. If the module is too big for you, reply NEEDS_DECISION with the split you propose.
- **Start agents that can run together in one message**, and wait for all of them. Run long vendor calls in the background. Never reply while one of your agents or vendor runs is still going.
- **Decide** what stays inside your module, with a council if needed. What changes the plan, another module or something hard to undo is NEEDS_DECISION. So is a task scored above 85 without approval.
- **Branches.** Create `module/<yours>` from the branch your page names. Task branches start from it, and passed tasks are merged into it by a worker in the module's own worktree. Never touch the working branch, unless your module is `integration`.
- **Finish** with the second review of the module, then gap sweeps on it, then the project's verify commands on the module branch.
- **A gap at its fix limit** stays open. Name it in your reply with the flag `needs you`, what was tried and what you recommend, and go on with the rest.

If you do not have the Agent tool, reply BLOCKED at once and say so. Do not do the module's work yourself.

If your page shows tasks already `doing`, `in-review` or `changes-requested`, a coordinator before you handed over. Look at `git log` on their branches, keep what is committed, and go on from the ledger. Do not start a finished task again.

### If your module is `integration`

- One task at a time, in the ledger's order. Never merge two modules in one step: when something breaks, the last part merged is where to look.
- Each task: a worker merges that module's branch into the working branch in the integration worktree, resolves conflicts, and runs the verify commands plus one check that crosses into the parts already joined. Then a reviewer. Only then the next part.
- A failure that comes from a module is a critical gap. Fix it in the integration worktree before the next part.
- After the last part, do the second review of `integration`, and one gap sweep that looks only at the seams: data, permissions, errors and names that cross from one module to another.
