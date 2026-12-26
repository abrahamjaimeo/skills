# coordinator

An agent skill that turns your coding agent into a coordinator of other agents. It does not write code. It plans the work, sizes each task, sends it to the cheapest model that can do it, has a different model review every result, closes the gaps the reviews find, and hands you a report.

**Cost warning.** One task means a worker run, a reviewer run and often a fix round. A council is five more runs. Expect many times the tokens of a single agent. The proposal report states a run budget before anything starts; read it.

## Requirements

| | |
|---|---|
| Agent | Claude Code. Other agents that load `SKILL.md` skills may work; only Claude Code is tested. |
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

## Install

With the [`skills` CLI](https://skills.sh):

```bash
npx -y skills add abrahamjaimeo/skills --skill coordinator --agent claude-code
```

Or copy the `coordinator/` folder of [abrahamjaimeo/skills](https://github.com/abrahamjaimeo/skills) into `~/.claude/skills/`.

## First use

In a git repository, ask:

> coordinator: the notes API skips the last note of every page. Own the fix.

What happens:

1. It creates a ledger, detects your model CLIs and sends read-only scouts to learn the code.
2. It writes a plan and gives you a **proposal report**. Nothing that writes starts until you approve.
3. Workers build in git worktrees, reviewers on a different model check each result, and gap sweeps run until a round finds nothing or the budget is reached.
4. You get a **delivery report**: what is now true, who did what, what is not verified.

It never pushes and never merges into a shared branch.

## Short agents

Each agent gets one small task and reads one page: that task's section of the ledger, at most 2000 characters of context plus its criteria. It stops at 30 tool calls or 15 minutes (`max_agent_steps` and `max_agent_minutes` in `PROJECT.md`), and what is left becomes a new task for a fresh agent.

### Lean agents

An agent pays for its tool list again on every step. With many connectors installed, a general agent can start at several times the size of one with a short tool list. This skill includes two agent types with only the basic tools. Copy them once, then start a new session:

```bash
mkdir -p ~/.claude/agents && cp ~/.claude/skills/coordinator/agents/*.md ~/.claude/agents/
```

Without them the coordinator still works, with the general agent.

## Reviews

Each task gets one review by a model other than the one that built it. When a module is finished it gets one second review as a whole, so 15 tasks in 3 modules take 18 reviews, not 30. Critical tasks get their own second review at once. Change it with `second_review: module | task | off` in the ledger's `PROJECT.md`; ledgers from older versions get the default written in. The trace shows how many tasks pass the first review and how often a second one finds something.

## Usage trace and improvements

Every run is measured with `scripts/run_trace.py`: tokens, steps and time per agent, which agents passed their limits and which went quiet. It reads this session's Claude Code transcripts on your machine and saves only numbers, agent labels and model names in the ledger (`traces/`). For other vendors it records time, not tokens. The transcript format is internal to Claude Code and may change; when it cannot be read, the trace says "not measured".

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

Per-project settings (autonomy, verify commands, council thresholds, round limits) are in `PROJECT.md` inside the ledger. Allowed models are in `MODELS.md`; delete a row to forbid a model.

## Autonomy

| Level | The coordinator does alone |
|---|---|
| 1 Propose | Plans and reports. The plan waits for you; once approved, its gap fixes do not wait again. |
| 2 Deliver (default) | Runs the approved plan and closes every gap it finds. |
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
