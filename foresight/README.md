# foresight

**Value your design while it is still alive.**

An agent skill that runs a premortem: it finds how a design will fail before you build it. It assumes the feature launched three months ago and failed, sends a few small agents to work out how, has others try to prove them wrong, and gives you flags ranked critical, high, medium or low. It changes nothing: no code, no design, no roadmap.

## Requirements

Claude Code. Other agents that load `SKILL.md` skills and can start subagents may work. No scripts, no dependencies. Optional: to run the agents on Gemini, install the [coordinator](../coordinator/) skill next to this one and Google's `agy` CLI.

## Install

```bash
npx -y skills add abrahamjaimeo/skills --skill foresight --agent claude-code
```

Or copy the `foresight/` folder of [abrahamjaimeo/skills](https://github.com/abrahamjaimeo/skills) into `~/.claude/skills/`.

## First use

> Haz un premortem de docs/passkey.md

> Use foresight on docs/passkey.md

> What could go wrong with the share-links item in roadmap/roadmap.json?

You get `foresight/<name>/report.md`: the verdict, each flag with its category, what went wrong, what it rests on, the first signal and a suggestion, and what was not examined. The report lists unfixed holes, so think before committing it to a public repository.

## Next to the other skills

| Question | Skill |
|---|---|
| What do we build, and in what order? | [roadmap-planner](../roadmap-planner/) |
| How will this design fail? | foresight |
| Build it and review it | [coordinator](../coordinator/) |

Each installs and works alone. foresight reads a roadmap but never edits it, and never starts another skill.

## What it costs

At most 4 agents for a small feature, 7 for one that touches login, money, data or an outside service, and 10 for a roadmap. Each agent reads only its own section of a context file and answers in a few steps. In one test, a one-page passkey design took 7 agents, and the longest ran for 14 seconds.

## Limits

- Flags are hypotheses about something that does not exist yet.
- It examines only the lenses it lists. No critical flags does not mean the design is safe.
- Medium and low flags are not challenged by a second agent unless they started higher.

## Development

Behaviour evals are in `evals/`, in the format of Claude Code's plugin eval runner. They start real agent runs and cost tokens. `evals/triggers.md` lists messages to check which skill starts when all three are installed.

## License

MIT. See [LICENSE](LICENSE).
