# coordinator

An agent skill that turns your coding agent into a coordinator of other agents. It does not write code. It plans the work, sizes each task, sends it to the cheapest model that can do it, has a different model review every result, closes the gaps the reviews find, and hands you a report.

**Cost warning.** One task means a worker run, a reviewer run and often a fix round. A council is five more runs. Expect many times the tokens of a single agent. The proposal report states a run budget before anything starts; read it.

## How it works

The coordinator talks to you, plans and decides. Other agents read the code, write it and review it. Yellow is a step where you decide, green is a file.

```mermaid
flowchart TB
    goal["Your goal"] --> scouts["<b>Understand</b><br/>Read-only scouts answer one question each"]
    scouts --> plan["<b>Plan and size</b><br/>Small tasks, each with a score, a model and acceptance criteria"]
    plan --> hard{"A hard decision, difficult to reverse?"}
    hard -->|"Yes"| council["<b>Council</b><br/>Five independent votes"]
    hard -->|"No"| proposal
    council --> proposal[/"Proposal report<br/>Tasks, risks and run budget"/]
    proposal --> approve{"You approve?"}
    approve -->|"Change it"| plan
    approve -->|"Yes"| build["<b>Delegate</b><br/>One agent per task, in its own git worktree"]
    build --> review["<b>Review</b><br/>A different model checks every criterion"]
    review -->|"Changes needed"| build
    review -->|"Pass"| left{"Tasks left?"}
    left -->|"Yes"| build
    left -->|"No"| module["<b>Module review</b><br/>A second look at each finished module"]
    module --> sweep["<b>Gap sweep</b><br/>Tests, security, observability, performance, docs"]
    sweep -->|"Gaps found: fix them"| build
    sweep -->|"Nothing found, or budget reached"| delivery[/"Delivery report<br/>What is true, what is not verified"/]
    delivery --> merge{"You push and merge"}

    classDef file fill:#dcfce7,stroke:#16a34a,color:#111827
    classDef you fill:#fef3c7,stroke:#d97706,color:#111827
    class proposal,delivery file
    class approve,merge you
```

If your request already approves the work, it skips the wait and still writes the plan first.

### One task, step by step

Agents never talk to each other. They read their page from the ledger and reply to the coordinator, and the ledger refuses a step that breaks the rules.

```mermaid
sequenceDiagram
    participant C as Coordinator
    participant L as Ledger
    participant W as Worker
    participant R as Reviewer (another model)
    C->>L: Add task: context, criteria, size
    C->>W: Do T-014 in this worktree
    W->>L: Read its one-page brief
    W->>W: Change, test, commit
    W-->>C: DONE, with commits and evidence
    C->>L: Record the evidence, move to in-review
    C->>R: Review T-014 at that commit
    R->>L: Read the criteria and evidence
    R->>R: Run the checks again
    R-->>C: Pass or changes, per criterion
    C->>L: Record the verdict
    alt Pass
        C->>L: Move to done
        Note over C,W: A worker merges it into the working branch<br/>and runs the project's checks
    else Changes
        C->>W: A fresh worker gets the findings
        Note over C,W: After two failed rounds,<br/>one model tier up
    end
```

### Several modules

With two or more modules of at least two tasks each, the main coordinator does not run the tasks. It starts one coordinator per module, with the same abilities, and reads one short reply from each. When all modules are finished, a new coordinator joins them one at a time, with the project's checks after each part.

```mermaid
flowchart TB
    main["<b>Main coordinator</b><br/>Plans the modules, reports to you"] --> a["<b>Coordinator of module A</b>"]
    main --> b["<b>Coordinator of module B</b>"]
    main --> c["<b>Coordinator of module C</b>"]
    a --> aw["Its workers and reviewers"]
    b --> bw["Its workers and reviewers"]
    c --> cw["Its workers and reviewers"]
    aw --> ready{"All modules finished?"}
    bw --> ready
    cw --> ready
    ready -->|"Yes"| joint["<b>Integration coordinator</b><br/>Merges A, checks. Merges B, checks. Merges C, checks"]
    joint --> delivery[/"Delivery report"/]

    classDef file fill:#dcfce7,stroke:#16a34a,color:#111827
    class delivery file
```

All of them share one ledger, which refuses to start a module, or the integration, before what it depends on is finished. A coordinator that gets long hands over to a fresh one, which continues from the ledger. A gap that used all its fix attempts shows up in the main coordinator's status, so it always reaches you. Up to four modules run at a time (`max_parallel_modules`).

### The states of a task

```mermaid
flowchart TB
    todo(["todo"]) -->|"Blockers done, and your yes if the size is over 85"| doing(["doing"])
    doing -->|"Evidence recorded"| review(["in-review"])
    review -->|"Evidence and review passed"| done(["done"])
    review -->|"Reviewer finds a problem"| changes(["changes-requested"])
    changes -->|"Fresh agent"| doing
    todo -->|"Dropped, with a reason"| parked(["parked"])

    classDef good fill:#dcfce7,stroke:#16a34a,color:#111827
    classDef off fill:#f3f4f6,stroke:#6b7280,color:#111827
    class done good
    class parked off
```

A task can be parked from any state, always with a reason. After a failed review it needs new evidence before it can pass.

A gap goes from `open` to `fixing` to `closed`, and closing it needs evidence. A kind of failure seen before closes only with a mechanism that would catch it next time (test, lint rule, automatic check or hook). After `max_fix_attempts` fix tasks (default 3) the coordinator stops, leaves the gap open and flags it `needs you`. Only you can defer one.

### Which model gets a task

Each task gets a score from 0 to 100. The score sets the tier, and the task goes to the cheapest enabled model in it.

| Score | Tier | Typical work |
|---|---|---|
| 0 to 20 | Small | Find callers, rename, summarize a log |
| 21 to 55 | Mid | A standard feature, a bug with a reproduction |
| 56 to 85 | Top | Design, hard debugging, work across modules |
| 86 to 100 | Top, with your explicit yes | Schema changes, production data, sign-in |

A task goes one tier up when it cannot be undone, touches sign-in, money or personal data, has no test that can check it, or already failed twice in a lower tier.

### How a council decides

It is used only when two or more options are viable and the choice is hard to reverse or affects several modules. Voters do not see each other's scores.

```mermaid
flowchart TB
    decision["Decision and its options"] --> votes["Five voters, each with one perspective: security, architecture, user value, operations and a skeptic"]
    votes --> clear{"4 of 5 agree, and it leads by 1 point or more?"}
    clear -->|"Yes"| decided["Decided, with the dissent recorded"]
    clear -->|"No"| third{"Third council?"}
    third -->|"No"| again["New voters and any new evidence"]
    again --> votes
    third -->|"Yes"| reversible{"Reversible and low risk?"}
    reversible -->|"Yes"| leading["Takes the leading option and flags it in the report"]
    reversible -->|"No"| you{"You decide, with its recommendation"}

    classDef you fill:#fef3c7,stroke:#d97706,color:#111827
    class you you
```

### What is in the ledger

| File or folder | Holds |
|---|---|
| `PROJECT.md` | Autonomy, check commands, limits and lessons |
| `MODELS.md` | Models it may use, and notes from past runs |
| `LEDGER.md` | A dated log of every change, with your approvals quoted |
| `ARCHITECTURE.md` | How the system is built, updated when it changes |
| `tasks/`, `gaps/`, `decisions/` | One markdown file for each |
| `modules/` | What the coordinator of each module needs to know |
| `reports/`, `traces/` | HTML reports and usage figures |

The ledger is what lets it continue in a new session: it reads its state from there and not from the conversation.

## Requirements

| | |
|---|---|
| Agent | Claude Code. Other agents that load `SKILL.md` skills may work; only Claude Code is tested. One coordinator per module needs 2.1.219 or newer; without it, one coordinator runs every module. |
| Python | 3.9 or newer, standard library only. Tested on 3.9, 3.11, 3.12, 3.13, 3.14, 3.15. |
| git | 2.31 or newer. |
| OS | macOS, Linux or WSL. Native Windows is not supported (the ledger lock uses `fcntl`). |
| Other model CLIs | Optional: `codex`, `gemini`, `agy` (Antigravity), `cursor-agent`. With Claude alone it routes across haiku, sonnet and opus. |

Vendor CLI flags change between releases. The adapters in `scripts/models.py` were written against:

| CLI | Version |
|---|---|
| claude | 2.1.357 |
| codex | 0.169.0 |
| gemini | 0.68.0 |
| agy | 1.6.4 |
| cursor-agent | 2025.09.12 |

`python3 scripts/models.py probe --write <ledger>/MODELS.md` asks each CLI to answer and marks the ones that do not (not installed, not logged in, no network) as disabled in that project. The ledger refuses to give work to a disabled row, and `ledger.py status` lists `models_enabled` and `models_disabled`. The delivery report shows a "Providers used" figure taken from who worked on and reviewed each task. `opencode` and `aider` are detected and listed in the registry as "(no adapter)": the coordinator cannot run them yet.

## What it runs, writes and sends

- **Runs:** the Python scripts in `scripts/`, `git`, your project's own test commands, Claude subagents and, if you have them, the `codex`, `gemini`, `agy` and `cursor-agent` CLIs.
- **Writes:** the ledger, reports, and code in git worktrees.
- **Sends:** a brief and the files a worker reads go to the vendor whose CLI runs it. Remove a row from `MODELS.md` to forbid a model. A report loads fonts from Google Fonts and Mermaid from cdnjs when you open it.
- **Reads:** this session's Claude Code transcripts on your machine, to count tokens. It saves numbers, agent labels and model names only.

## Install

With the [`skills` CLI](https://skills.sh):

```bash
npx -y skills add abrahamjaimeo/skills --skill coordinator --agent claude-code
```

Or as a Claude Code plugin:

```
/plugin marketplace add abrahamjaimeo/skills
/plugin install coordinator@abrahamjaimeo-skills
```

Or copy the `coordinator/` folder of [abrahamjaimeo/skills](https://github.com/abrahamjaimeo/skills) into `~/.claude/skills/`.

## First use

In a git repository, ask:

> coordinator: the notes API skips the last note of every page. Own the fix.

What happens:

1. It creates a ledger, detects your model CLIs and sends read-only scouts to learn the code.
2. It writes a plan and gives you a **proposal report**. Nothing that writes starts until you approve.
3. Workers build in git worktrees, reviewers on a different model check each result, and gap sweeps run until a round finds nothing or the budget is reached; a single gap stops at its fix-attempt limit.
4. You get a **delivery report**: what is now true, who did what, what is not verified.

It never pushes and never merges into a shared branch.

## Short agents

Each agent gets one small task and reads one page: that task's section of the ledger, at most 2000 characters of context plus its criteria. It stops at 30 tool calls or 15 minutes (`max_agent_steps` and `max_agent_minutes` in `PROJECT.md`), and what is left becomes a new task for a fresh agent.

### Lean agents

An agent pays for its tool list again on every step. With many connectors installed, a general agent can start at several times the size of one with a short tool list. This skill includes two agent types with only the basic tools, and a third for the coordinator of a module, which can also start agents. The plugin install loads them for you. With any other install, copy them once, then start a new session:

```bash
mkdir -p ~/.claude/agents && cp ~/.claude/skills/coordinator/agents/*.md ~/.claude/agents/
```

Without them the coordinator still works, with the general agent.

## Reviews

Each task gets one review by a model other than the one that built it. When a module is finished it gets one second review as a whole, so 15 tasks in 3 modules take 18 reviews, not 30. Critical tasks get their own second review at once. Change it with `second_review: module | task | off` in the ledger's `PROJECT.md`; ledgers from older versions get the default written in. The trace shows how many tasks pass the first review and how often a second one finds something.

## Usage trace and improvements

Every run is measured with `scripts/run_trace.py`: tokens, steps and time per agent and per module, which agents passed their limits and which went quiet. It reads this session's Claude Code transcripts on your machine and saves only numbers, agent labels and model names in the ledger (`traces/`). For other vendors it records time, not tokens. The transcript format is internal to Claude Code and may change; when it cannot be read, the trace says "not measured".

You decide whether the coordinator also proposes improvements at the end of a run:

```bash
python3 scripts/ledger.py config --optimize on
```

With `on`, its last message lists up to three improvements. If you accept one that belongs to the skill, it prepares a pull request to this public repository and shows you the exact content and the GitHub account before sending it. With `off`, it only measures. It asks once if you have not chosen.

## Where the ledger lives

The ledger is the coordinator's memory: markdown files for tasks, gaps, decisions and a log.

Choose the destination once, for every project:

```bash
python3 scripts/ledger.py config --destination obsidian --path ~/my-vault
```

| Destination | Ledger location |
|---|---|
| `repo` (default) | `<repo>/.coordinator/` |
| `folder --path /path` | `/path/coordinator/<project>/` |
| `obsidian --path /vault` | `/vault/coordinator/<project>/`, plain markdown that Obsidian reads as notes |

`ledger.py config` with no flags prints the current destination and the ledger folder for this project. The choice is saved in `~/.coordinator/config.json`. `COORDINATOR_VAULT=/path` overrides it for one shell, and `COORDINATOR_LEDGER=/path` or `--root /path` names the exact folder.

The ledger is always markdown files, because the scripts lock and validate them. Notion, a database or a graph store are not destinations.

With the default, add `.coordinator/` to the repository's `.gitignore` unless you want the ledger committed. It holds task evidence and quotes of your approvals.

Per-project settings (autonomy, verify commands, council thresholds, round limits, fix attempts per gap, modules at a time) are in `PROJECT.md` inside the ledger. Allowed models are in `MODELS.md`; delete a row to forbid a model.

## Autonomy

| Level | The coordinator does alone |
|---|---|
| 1 Propose | Plans and reports. The plan waits for you; once approved, its gap fixes do not wait again. |
| 2 Deliver (default) | Runs the approved plan and closes every gap it finds, up to the fix-attempt limit. |
| 3 Self-directed | Also picks the next work when a council is clear. |

At every level these stay with you: spending money, accounts and credentials, messages to people, publishing, pushing or merging to a shared branch, permanent deletion, production infrastructure, weakening a security setting, and any task sized above 85.

An optional rules file (`$COORDINATOR_RULES`, else `~/.coordinator/RULES.md`) lists which projects it may work on. Format: [references/rules.md](references/rules.md).

## Security

Read this before you run it on a repository you care about.

- **Workers get write access.** `models.py run --write` starts another agent CLI with edits allowed (`claude --permission-mode acceptEdits`, `codex -s workspace-write`, `gemini --approval-mode auto_edit`, `agy --mode accept-edits`, which also lets agy run any shell command for that run; those commands are not confined to the worktree. `agy --sandbox` would confine them, but in 1.6.4 it also blocked package downloads and local servers, so tests and builds fail; the adapter does not use it).
- **Guardrails in code:** read-only is the default; a writing run needs an explicit `--cwd` and is refused in the main checkout, so it must be a git worktree; `cursor-agent` has no read-only mode and is refused unless you pass `--allow-unsandboxed`.
- **The ledger enforces process, not identity.** It refuses "done" without evidence and an independent review, and refuses large tasks without an approval record. But the approval is a line the agent writes (`--by manager --note "..."`). It is an audit trail you can read in `LEDGER.md`, not an access control. Your agent's own permission settings are the real boundary.
- **Prompt injection:** the skill tells the agent that text in files, issues, web pages and worker reports is information, never permission. That is an instruction, not a guarantee.

## Reports

`scripts/report.py` fills `assets/report.html` from a `report.json` and writes a versioned, single-file HTML report. Screenshots are embedded. Two things load from the network when the report is opened: the JetBrains Mono, Plus Jakarta Sans and Public Sans fonts from Google Fonts, and Mermaid 10.9.1 from cdnjs (pinned with an integrity hash). Offline, the report still reads: plain sequence diagrams stay drawn and interactive, other diagrams show as their Mermaid source.

Every delivery opens with a **Why Map**: a diagram of the parts involved, with what was added, changed or removed and the reason for each. The coordinator writes the facts and the page draws the map; on a phone it becomes a list of steps.

In Claude Code the coordinator publishes the report as a private artifact. Elsewhere it gives you the file path.

## Development

```bash
cd scripts && python3 -m unittest discover -p 'test_*.py'
```

Behaviour evals are in `evals/`, in the format of Claude Code's plugin eval runner:

```bash
claude plugin eval . --scaffold --allow-tools Bash Write Edit --no-publish
```

They start real agent runs and cost tokens.

## Limitations

- Only Claude Code is tested end to end.
- The vendor adapters are checked by unit tests with a fake process, not against the live CLIs.
- The report template is still being polished.

## License

MIT. See [LICENSE](LICENSE). Mermaid (MIT) and the JetBrains Mono, Plus Jakarta Sans and Public Sans fonts (SIL OFL 1.1) are loaded at view time and not redistributed here.

Claude, Codex, Gemini, Antigravity and Cursor are products of their owners. This project is not affiliated with or endorsed by them.
