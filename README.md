# skills

Agent skills for Claude Code.

| Skill | What it does |
|---|---|
| [roadmap-planner](roadmap-planner/) | Decides what to build and in what order. Give it your roadmap and guidelines, or ask it to explore, and it returns an HTML roadmap with a Gantt chart, execution order, prerequisites and milestones. Every roadmap opens with an overview of what is delivered and where it fits; ask to see the high level first and it stops for you to confirm. |
| [foresight-premortem](foresight-premortem/) | Runs a premortem on a design, feature or roadmap before you build it. Small agents work out how it could fail, and you get risks ranked critical, high, medium or low. |
| [coordinator](coordinator/) | Carries out multi-task work through other agents: plans, delegates, reviews every result and reports. Uses many times the tokens of a single agent. |

## Which one to use

| You have | You want | Use | You get |
|---|---|---|---|
| An idea, a backlog or a project | To know what to build first | roadmap-planner | `roadmap.json` and an HTML report with a Gantt chart |
| A design or roadmap, not built yet | To know how it could fail | foresight-premortem | `report.md` with ranked risks |
| Approved work with several tasks | It built, reviewed and reported | coordinator | Reviewed commits on a branch and an HTML delivery report |

## How they fit together

The three skills can follow one another. Each also installs and works alone, and you decide when to move to the next.

```mermaid
flowchart TB
    idea["Idea, backlog or project"] --> planner["<b>roadmap-planner</b><br/>What to build, in what order"]
    planner --> roadmap[/"roadmap.json<br/>HTML report with Gantt chart"/]
    roadmap --> foresight["<b>foresight-premortem</b><br/>How could this fail?"]
    design["A design you already have"] --> foresight
    foresight --> risks[/"report.md<br/>Risks, critical to low"/]
    risks --> choose{"You choose what to act on"}
    choose -->|"change the plan"| planner
    choose -->|"build it"| coordinator["<b>coordinator</b><br/>Plan, delegate, review"]
    coordinator --> delivery[/"Reviewed commits<br/>HTML delivery report"/]

    classDef skill fill:#dbeafe,stroke:#2563eb,color:#111827
    classDef file fill:#dcfce7,stroke:#16a34a,color:#111827
    classDef you fill:#fef3c7,stroke:#d97706,color:#111827
    class planner,foresight,coordinator skill
    class roadmap,risks,delivery file
    class choose you
```

In every diagram of this repository, yellow is a step where you decide and green is a file you get. Each skill's README explains its own steps in detail.

## Install

With the [`skills` CLI](https://skills.sh):

```bash
npx -y skills add abrahamjaimeo/skills --skill roadmap-planner --agent claude-code
```

```bash
npx -y skills add abrahamjaimeo/skills --skill foresight-premortem --agent claude-code
```

```bash
npx -y skills add abrahamjaimeo/skills --skill coordinator --agent claude-code
```

Or as Claude Code plugins, one per skill:

```
/plugin marketplace add abrahamjaimeo/skills
/plugin install foresight-premortem@abrahamjaimeo-skills
```

Use one method or the other. Installing the same skill both ways lists it twice.

## Short versions for Claude's plugin directory

Claude's plugin directory does not accept scripts from individual authors, so it gets short versions of two skills: [roadmap-planner-lite](directory/roadmap-planner-lite/) and [coordinator-lite](directory/coordinator-lite/). They have no scripts, no HTML reports and no models from other vendors. If you install from this repository, use the complete ones above, not both.

## Also in this repository

[cv-polish](cv-polish/) is a separate skill that does not work with the others. It audits and polishes a senior CV through a fact-checking interview. Its [README](cv-polish/README.md) explains how it works and how to install it.

## Contributing

Ideas, bug reports and small fixes are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT. See [LICENSE](LICENSE).
