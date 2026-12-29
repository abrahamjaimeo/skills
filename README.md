# skills

Agent skills for Claude Code.

| Skill | What it does |
|---|---|
| [roadmap-planner](roadmap-planner/) | Decides what to build and in what order. Give it your roadmap and guidelines, or ask it to explore, and it returns an HTML roadmap with a Gantt chart, execution order, prerequisites and milestones. |
| [foresight](foresight/) | Runs a premortem on a design, feature or roadmap before you build it. Small agents work out how it could fail, and you get risks ranked critical, high, medium or low. |
| [coordinator](coordinator/) | Carries out multi-task work through other agents: plans, delegates, reviews every result and reports. Uses many times the tokens of a single agent. |
| [cv-polish](cv-polish/) | Audits and polishes a senior general CV through a fact-checking interview. Closes gaps, confirms every claim before drafting, and outputs a one-page PDF plus a self-contained HTML change diff. |

## Which one to use

| You have | You want | Use | You get |
|---|---|---|---|
| An idea, a backlog or a project | To know what to build first | roadmap-planner | `roadmap.json` and an HTML report with a Gantt chart |
| A design or roadmap, not built yet | To know how it could fail | foresight | `report.md` with ranked risks |
| Approved work with several tasks | It built, reviewed and reported | coordinator | Reviewed commits on a branch and an HTML delivery report |
| A senior CV | It checked and rewritten without invented claims | cv-polish | A one-page PDF and an HTML list of every change |

## How they fit together

The three engineering skills can follow one another. Each also installs and works alone, and you decide when to move to the next.

```mermaid
flowchart TB
    idea["Idea, backlog or project"] --> planner["<b>roadmap-planner</b><br/>What to build, in what order"]
    planner --> roadmap[/"roadmap.json<br/>HTML report with Gantt chart"/]
    roadmap --> foresight["<b>foresight</b><br/>How could this fail?"]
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

cv-polish is separate from that chain:

```mermaid
flowchart LR
    cv["Your CV"] --> polish["<b>cv-polish</b><br/>Audit and interview"]
    polish --> confirm{"You confirm every fact"}
    confirm --> pdf[/"One-page PDF<br/>HTML list of changes"/]

    classDef skill fill:#dbeafe,stroke:#2563eb,color:#111827
    classDef file fill:#dcfce7,stroke:#16a34a,color:#111827
    classDef you fill:#fef3c7,stroke:#d97706,color:#111827
    class polish skill
    class pdf file
    class confirm you
```

In every diagram of this repository, yellow is a step where you decide and green is a file you get. Each skill's README explains its own steps in detail.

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

## License

MIT. See [LICENSE](LICENSE).
