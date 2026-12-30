# foresight

**Value your design while it is still alive.**

An agent skill that runs a premortem: it finds how a design will fail before you build it. It assumes the feature launched three months ago and failed, sends a few small agents to work out how, has others try to prove them wrong, and gives you flags ranked critical, high, medium or low. It changes nothing: no code, no design, no roadmap.

## How it works

One agent holds the whole picture. The others each get one question and one section of context. Yellow is a step where you take part, green is a file.

```mermaid
flowchart TB
    design["A design, feature or roadmap that is not built yet"] --> frame["<b>Frame</b><br/>What it does, for whom, and what counts as failure"]
    frame --> facts["<b>Gather the few facts that matter</b><br/>from the design and the repository"]
    facts --> lenses["<b>Pick lenses</b><br/>Drop any with nothing to look at"]
    lenses --> context[/"context.md<br/>One section per lens, 40 lines at most"/]
    context --> round1["<b>Round 1: the incident</b><br/>One agent per lens explains how it failed"]
    round1 --> merge["<b>Merge</b><br/>Join duplicates, apply the priority rules"]
    merge --> serious{"Critical or high flags?"}
    serious -->|"Yes"| round2["<b>Round 2: the challenge</b><br/>Fresh agents try to refute them"]
    serious -->|"No"| report
    round2 --> fresh{"New critical or high flag?"}
    fresh -->|"Yes, and agents left"| round3["<b>Round 3</b><br/>Challenge that flag too"]
    fresh -->|"No, or no agents left"| report
    round3 --> report[/"report.md<br/>Verdict, flags, what was not examined"/]
    report --> decide{"You choose which flags become work"}

    classDef file fill:#dcfce7,stroke:#16a34a,color:#111827
    classDef you fill:#fef3c7,stroke:#d97706,color:#111827
    class context,report file
    class decide you
```

### What each agent sees

No agent sees the conversation, the whole design or another agent's answer. A challenger gets the flag without its priority or author, so it judges the story and not who told it. This is a normal run, with a cap of 7 agents:

```mermaid
sequenceDiagram
    participant You
    participant F as foresight
    participant L as Lens agents
    participant C as Challengers
    You->>F: Premortem of docs/passkey.md
    F->>F: Write context.md
    par One agent per lens
        F->>L: security section only
        F->>L: data section only
        F->>L: observability section only
        F->>L: rollout section only
    end
    L-->>F: Up to 3 failures each, or NONE
    F->>F: Join duplicates and set priorities
    F->>C: Critical and high flags, no priority or author
    C-->>F: STANDS, WEAKER or REFUTED, with a reason
    F->>F: Drop the refuted, write report.md
    F-->>You: Verdict and the flags that matter
```

### The lenses

It picks two or three for a small run, four or five for a normal one and at most seven for a large one.

| Lens | Looks for |
|---|---|
| security | Ways around the front door: recovery, support, old sessions, other users' data |
| data | Lost, duplicated or orphaned records, two writes at once, restores |
| performance | What grows with users or rows, and ten times today's load |
| observability | Failures nobody notices or can explain |
| dependencies | An outside service, device or browser that is slow, down or changed |
| rollout | Old and new versions together, half-done migrations, no way back |
| adoption | People who cannot or will not use it |
| cost | A bill or workload that grows faster than its value |

### From flag to verdict

Every flag says what it rests on: a **quote** from the design, an **omission** that was checked, or an **assumption** nobody confirmed.

```mermaid
flowchart TB
    flag["A flag that was not refuted"] --> severe{"Lost or leaked data, access by the wrong person, or a full outage?"}
    severe -->|"No"| many{"Would many users notice, or is it much costlier to fix after launch?"}
    severe -->|"Yes"| proven{"Can each step be written down without an unconfirmed assumption?"}
    proven -->|"Yes"| critical["<b>Critical</b>"]
    proven -->|"No"| many
    many -->|"Yes"| high["<b>High</b>"]
    many -->|"No"| low["<b>Medium or low</b>"]
    critical --> stop["Verdict: <b>Stop</b>"]
    high --> changes["Verdict: <b>Go with changes</b><br/>if nothing is critical"]
    low --> none["Verdict: <b>No blockers found</b><br/>if nothing is critical or high"]

    classDef red fill:#fee2e2,stroke:#dc2626,color:#111827
    classDef orange fill:#ffedd5,stroke:#ea580c,color:#111827
    classDef grey fill:#f3f4f6,stroke:#6b7280,color:#111827
    class critical,stop red
    class high,changes orange
    class low,none grey
```

It never says "safe" or "ready". The worst flag that stands sets the verdict.

## Requirements

Claude Code. Other agents that load `SKILL.md` skills and can start subagents may work. No scripts, no dependencies. Optional: to run the agents on Gemini, install the [coordinator](../coordinator/) skill next to this one and Google's `agy` CLI.

## What it runs, writes and sends

- **Runs:** no scripts of its own. It starts at most 10 read-only agents in your Claude Code session.
- **Writes:** only inside `foresight/` in your project.
- **Sends:** it may do a web search when an outside fact decides a flag, without secrets or personal data. If you ask for Gemini, it passes one section of the design at a time to Google's `agy` CLI through the coordinator skill. Nothing else leaves Claude Code.

## Install

```bash
npx -y skills add abrahamjaimeo/skills --skill foresight --agent claude-code
```

Or as a Claude Code plugin:

```
/plugin marketplace add abrahamjaimeo/skills
/plugin install foresight-premortem@abrahamjaimeo-skills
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

Behaviour evals are in the repository's [evals/foresight](https://github.com/abrahamjaimeo/skills/tree/main/evals/foresight) folder, in the format of Claude Code's plugin eval runner. Copy that folder into a scratch copy of the plugin as `evals/` to run them. They start real agent runs and cost tokens. Its `triggers.md` lists messages to check which skill starts when all three are installed.

## License

MIT. See [LICENSE](LICENSE).
