# roadmap-planner

An agent skill that makes roadmaps. Give it the roadmap you want plus your guidelines, or tell it to explore and it proposes ideas and decides what matters most. Either way you get a `roadmap.json` and an HTML report with the schedule computed from it. It plans only: it does not build, create tickets or publish.

Every roadmap opens with an overview: what will be delivered and for whom, where it sits in the product or system (a roadmap for one module says what it plugs into), its use cases and a Why Map: a diagram of how the parts the roadmap touches connect, in series, in parallel or one to several, with each new or changed part marked, numbered and explained by the reason for it. The items and the Gantt chart follow on the same page, with no stop in between. Updating a roadmap that has no overview adds one.

If you ask to see or confirm the high level first, or for just a high-level roadmap, it first writes an outline of 3 to 7 big blocks, with its own overview, in `roadmap/outline/`, and stops. The detailed roadmap comes once you confirm, and every item names its block.

## How it works

The agent decides what goes in and why. A script computes every date, so the schedule follows from the data and the same file always gives the same result. Yellow is a step where you take part, green is a file.

```mermaid
flowchart TB
    ask{"What do you give it?"}
    ask -->|"Your items and order"| given["<b>Given</b><br/>Keeps your items and priorities, adds missing prerequisites"]
    ask -->|"A project to explore"| explore["<b>Explore</b><br/>Finds candidates with evidence, scores them and cuts"]
    given --> questions{"Asks you at most once: horizon, capacity, hard dates"}
    explore --> questions
    questions -->|"High level first, on request"| outline{"<b>Outline</b><br/>3 to 7 blocks in outline/<br/>It stops for you to confirm or change it"}
    outline -->|"once you confirm"| write
    questions -->|"Default"| write["Writes the overview, then items, prerequisites, priorities and milestones"]
    write --> json[/"roadmap.json"/]
    json --> check["Script: <b>check</b><br/>Validates and computes the schedule"]
    check --> ok{"Valid, and the plan makes sense?"}
    ok -->|"No: fix the plan"| write
    ok -->|"Yes"| render["Script: <b>render</b>"]
    render --> html[/"v1.html, v2.html, ..."/]
    html --> deliver["Recommendation, end date, late milestones, open questions"]
    deliver -.->|"You report progress or a slip, or give it a coordinator report"| write

    classDef file fill:#dcfce7,stroke:#16a34a,color:#111827
    classDef you fill:#fef3c7,stroke:#d97706,color:#111827
    class json,html file
    class ask,questions,outline you
```

You can mix both ways in: your guidelines become limits for what it explores. Items you named are marked `given` and items it found are marked `proposed`.

### How it explores

It only reads. In a large project it can send up to eight small agents, each with one question about one source.

```mermaid
flowchart TB
    sources["<b>Sources, in this order</b><br/>Your words, docs, code, TODO comments, tests, git history, issues, web"]
    sources --> candidates["<b>At least ten candidates</b><br/>Value, risk, debt and growth, each with its evidence"]
    candidates --> score["<b>Score</b><br/>impact × confidence ÷ effort"]
    score --> cut{"Fits the horizon and capacity?"}
    cut -->|"Yes, or you named it: 5 to 15 items"| challenge["<b>Argue against the first item</b><br/>What would make it wrong?"]
    cut -->|"No, and you did not name it"| later[/"later<br/>Each with a specific reason"/]
    challenge --> items[/"items in roadmap.json"/]

    classDef file fill:#dcfce7,stroke:#16a34a,color:#111827
    class later,items file
```

If you asked for the outline first, the same evidence feeds it, grouped into 3 to 7 blocks, and the cut to 5 to 15 items happens after you confirm it.

The score orders the discussion, it does not decide. A prerequisite or a risk of losing data can go ahead of a higher score, and the roadmap says why.

### How the schedule is computed

```mermaid
flowchart TB
    input[/"Items: duration, priority, needs<br/>Plan: start, unit, capacity"/]
    input --> pins["1. Reserve the slots of items pinned to a date with <code>at</code>"]
    pins --> inherit["2. A prerequisite takes the best priority of anything that depends on it"]
    inherit --> place["3. Of the items whose prerequisites are placed, put the most important in the earliest free slot"]
    place --> more{"Items left?"}
    more -->|"Yes"| place
    more -->|"No"| results["4. Compute slack, the critical items and each milestone's date"]
    results --> late{"Milestone after its due date?"}
    late -->|"Yes"| flagged["Marked as late"]
    late -->|"No"| fine["On time"]

    classDef file fill:#dcfce7,stroke:#16a34a,color:#111827
    class input file
```

An example with one developer. Sharing is your first priority, but it needs accounts, which you put last:

| Item | Your priority | Needs | Scheduled |
|---|---|---|---|
| Sharing | 1 | Accounts | Weeks 4 and 5 |
| Export | 2 | | Weeks 6 and 7 |
| Accounts | 3 | | Weeks 1 to 3, because it inherits priority 1 from Sharing |

Your priorities stay as you wrote them. The reply tells you which item has to wait and for what.

## Requirements

- Claude Code. Other agents that load `SKILL.md` skills may work.
- Optional: to explore with Gemini, the [coordinator](../coordinator/) skill installed next to this one and Google's `agy` CLI.
- Python 3.9 or newer, standard library only.

## What it runs, writes and sends

- **Runs:** `scripts/roadmap.py`, Python standard library only, no network.
- **Reads:** the transcript that Claude Code keeps on your computer for the current session, only to record which agents made the roadmap: their names, models, tokens and times, never what they read or wrote. That goes into the page, behind the Agents button.
- **Writes:** only in the roadmap folder, `roadmap/` by default.
- **Sends:** when it explores, it may do web searches for market facts, without private project details. If you ask for Gemini, it passes small questions to Google's `agy` CLI through the coordinator skill. Nothing else leaves Claude Code.

## Install

```bash
npx -y skills add abrahamjaimeo/skills --skill roadmap-planner --agent claude-code
```

Or as a Claude Code plugin:

```
/plugin marketplace add abrahamjaimeo/skills
/plugin install roadmap-planner@abrahamjaimeo-skills
```

Or copy the `roadmap-planner/` folder of [abrahamjaimeo/skills](https://github.com/abrahamjaimeo/skills) into `~/.claude/skills/`.

## First use

Give it the roadmap:

> Make me a roadmap: share notes by link, then a mobile app, then user accounts. One developer, starting January 4.

It keeps your items and priorities, adds missing prerequisites marked as proposed, and tells you where your order cannot work: a prerequisite is scheduled ahead of what needs it.

Or let it explore:

> explora este proyecto y propón un roadmap para el próximo trimestre

It reads the project without changing it, lists candidates with evidence, scores them, and records what it cut and why. The page opens with the overview. Ask to see the high level first if you want to confirm it before the detail.

Files go to `roadmap/` in your project unless you name another folder.

### Keep it up to date

Tell it how things are going:

> Update the roadmap: accounts is done, it took two weeks longer. Sharing started today.

Or give it a report from the [coordinator](../coordinator/) skill:

> Update the roadmap with this coordinator report: .coordinator/reports/R-003/v2.html

It edits the same roadmap, marks each item as done, in progress or still to do, moves the dates and renders the next version, which shows the overall progress and what changed. A finished task is not always a finished item, so when the match is not clear it leaves the item as it was and asks you.

## What the report shows

- The overview: headline, where it fits, use cases and the Why Map (how the parts it touches connect, and the reason behind each new or changed one).
- The recommendation and the decisions it needs from you.
- A Gantt chart with milestones and the critical path.
- What can start first and what each step unlocks, and a prerequisite diagram.
- Milestones with their dates, late ones flagged and reached ones marked.
- Items ranked by priority, with why, done when and slack.
- What was left out, and the assumptions.
- From the second version on, what was added, changed or removed.

The script can also be run by hand:

```bash
python3 scripts/roadmap.py check roadmap/roadmap.json    # validate and print the schedule
python3 scripts/roadmap.py render roadmap/roadmap.json   # write v1.html, v2.html, ...
python3 scripts/roadmap.py report path/to/v2.html         # print the tasks of a coordinator report
python3 scripts/roadmap.py agents roadmap/roadmap.json --session ID   # add the agents of a past session to the newest page
```

The file format is in [references/roadmap-json.md](references/roadmap-json.md). A sample is in [examples/roadmap.json](examples/roadmap.json).

## Limits

- Durations are estimates. The schedule is only as good as they are.
- `capacity` is one number for the whole team: no skills, roles or per-person load.
- No calendars or holidays. The `day` unit counts Monday to Friday.

## Development

```bash
cd scripts && python3 -m unittest discover -p 'test_*.py'
```

Behaviour evals are in `evals/`, in the format of Claude Code's plugin eval runner (`claude plugin eval . --scaffold --allow-tools Bash Write Edit --no-publish`). `--scaffold` runs each case's setup script as you. They start real agent runs and cost tokens.

## License

MIT. See [LICENSE](LICENSE). The page embeds a subset of the Archivo font, under the [SIL Open Font License 1.1](assets/OFL.txt).
