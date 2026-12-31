# coordinator-lite

**Hand over the work, keep the decisions.**

An agent skill for engineering work with several tasks. Claude writes a plan and waits for your approval. Then it gives each task to a subagent, has a different one review the result, and tells you what is now true and what was not verified.

## How it works

```mermaid
flowchart TB
    ask["Work with several tasks"] --> plan["<b>Plan</b><br/>Small tasks, each with its checks"]
    plan --> approve{"You approve the plan"}
    approve --> build["<b>Build</b><br/>One fresh subagent per task"]
    build --> review["<b>Review</b><br/>A different subagent repeats the checks"]
    review -->|"Changes"| build
    review -->|"Pass"| gaps["<b>Close the gaps</b><br/>and review the whole change once"]
    gaps --> report[/"coordinator-lite/report.md"/]

    classDef file fill:#dcfce7,stroke:#16a34a,color:#111827
    classDef you fill:#fef3c7,stroke:#d97706,color:#111827
    class report file
    class approve you
```

## First use

> Coordinate this: the notes API skips the last note of every page, and deleting a note leaves its comments behind. Fix both, with tests.

> Coordina este trabajo: agrega búsqueda y paginación a las notas, con pruebas.

You first get a plan with the tasks, the risks and the most runs it will use. Nothing changes in your project until you approve.

## What it runs, writes and sends

- **Runs:** no scripts of its own. It starts Claude subagents, and they run your project's own checks under your permission settings.
- **Writes:** your project's code after you approve, and `plan.md` and `report.md` in `coordinator-lite/`.
- **Sends:** nothing of its own to outside services. See [PRIVACY.md](PRIVACY.md).

It leaves these to you: publishing, shared branches, spending, accounts, messages to people, permanent deletion and production.

## What it costs

Many times the tokens of a single agent, because each task has a builder and a reviewer. For one small change, ask Claude directly.

## Limits

- It needs an app where Claude can start subagents and edit your project, such as Claude Code.
- The approval and review rules are instructions to Claude, not a lock. Your permission settings are the real boundary.
- Reviews find many problems, not all of them.

## The complete version

This is the short version. The complete one, [coordinator](https://github.com/abrahamjaimeo/skills/tree/main/coordinator), adds a checked ledger, models from other vendors, a coordinator per module and HTML reports. It is a separate skill, in the author's public repository and outside this directory. It runs Python scripts on your computer and can start other vendors' tools, so read its security section first. This plugin does not install it.

Use one or the other. If both are present, this one steps aside.

## License

MIT. See [LICENSE](LICENSE).
