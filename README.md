# skills

Agent skills for Claude Code.

| Skill | What it does |
|---|---|
| [roadmap-planner](roadmap-planner/) | Decides what to build and in what order. Give it your roadmap and guidelines, or ask it to explore, and it returns an HTML roadmap with a Gantt chart, execution order, prerequisites and milestones. |
| [foresight](foresight/) | Runs a premortem on a design, feature or roadmap before you build it. Small agents work out how it could fail, and you get risks ranked critical, high, medium or low. |
| [coordinator](coordinator/) | Carries out multi-task work through other agents: plans, delegates, reviews every result and reports. Uses many times the tokens of a single agent. |
| [cv-polish](cv-polish/) | Audits and polishes a senior general CV through a fact-checking interview. Closes gaps, confirms every claim before drafting, and outputs a one-page PDF plus a self-contained HTML change diff. |

## Install

With the [`skills` CLI](https://skills.sh):

```bash
npx -y skills add abrahamjaimeo/skills --skill roadmap-planner --agent claude-code
```

```bash
npx -y skills add abrahamjaimeo/skills --skill foresight --agent claude-code
```

```bash
npx -y skills add abrahamjaimeo/skills --skill coordinator --agent claude-code
```

```bash
npx -y skills add abrahamjaimeo/skills --skill cv-polish --agent claude-code
```

## Deprecated

[flight-plan](flight-plan/) and [pilot](pilot/) are no longer maintained and do not start on their own. Use roadmap-planner and coordinator instead.

## License

MIT. See [LICENSE](LICENSE).
