# skills

Agent skills for Claude Code.

| Skill | What it does |
|---|---|
| [roadmap-planner](roadmap-planner/) | Decides what to build and in what order. Give it your roadmap and guidelines, or ask it to explore, and it returns an HTML roadmap with a Gantt chart, execution order, prerequisites and milestones. |
| [coordinator](coordinator/) | Carries out multi-task work through other agents: plans, delegates, reviews every result and reports. Uses many times the tokens of a single agent. |

## Install

With the [`skills` CLI](https://skills.sh):

```bash
npx -y skills add abrahamjaimeo/skills --skill roadmap-planner --agent claude-code
```

```bash
npx -y skills add abrahamjaimeo/skills --skill coordinator --agent claude-code
```

## Deprecated

[flight-plan](flight-plan/) and [pilot](pilot/) are no longer maintained and do not start on their own. Use roadmap-planner and coordinator instead.

## License

MIT. See [LICENSE](LICENSE).
