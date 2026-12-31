# roadmap-planner-lite

**Decide what to build first, and know why.**

An agent skill that turns a backlog, or a project it explores, into a prioritized roadmap in one Markdown file. It puts prerequisites before what needs them, says what it left out, and changes nothing in your code.

## How it works

```mermaid
flowchart TB
    given["Your items and guidelines"] --> choose["<b>Choose</b><br/>5 to 15 items, each with a reason"]
    explore["Or your project, read without changing it"] --> choose
    choose --> order["<b>Order</b><br/>Prerequisites first, then priority"]
    order --> check["<b>Check</b><br/>Every start, overlap and milestone"]
    check --> file[/"roadmap/roadmap.md"/]
    file --> decide{"You decide what to change"}

    classDef file fill:#dcfce7,stroke:#16a34a,color:#111827
    classDef you fill:#fef3c7,stroke:#d97706,color:#111827
    class file file
    class decide you
```

## First use

> Make me a roadmap: share notes by link, then a mobile app, then user accounts. One developer.

It keeps your items, notices that sharing needs accounts, puts accounts first and tells you why.

> Explora este proyecto y propón un roadmap para el próximo trimestre

It lists candidates with their evidence, ranks them, and records what it cut and the reason.

To update, say what happened: "accounts took two weeks longer".

## What you get

One file with the recommendation, the decisions it needs from you, the order with estimated weeks, the milestones, what was left out and the assumptions.

## What it runs, writes and sends

- **Runs:** no scripts of its own.
- **Writes:** only the roadmap file, in `roadmap/` unless you name another folder.
- **Sends:** nothing of its own to outside services. See [PRIVACY.md](PRIVACY.md).

## Limits

- Claude places the weeks and checks them; no program computes them. Review the dates before you promise them to someone.
- Durations are estimates.
- It counts whole weeks, without holidays or people's calendars.

## The complete version

This is the short version. The complete one, [roadmap-planner](https://github.com/abrahamjaimeo/skills/tree/main/roadmap-planner), adds a computed schedule and an HTML report with a Gantt chart. It is a separate skill, in the author's public repository and outside this directory, and it runs a Python script on your computer. This plugin does not install it.

Use one or the other. If both are present, this one steps aside.

## License

MIT. See [LICENSE](LICENSE).
