# Reports

> `$CO` below means the `scripts/` folder of this skill, as an absolute path (see `SKILL.md`). Run every command from the project folder.

You never write report HTML. You write `report.json` and run the generator. The fixed design is what makes every report read the same way: answer first, then key figures, then evidence, ranked rows last.

## Two kinds

| | Proposal (`"kind": "proposal"`) | Delivery (`"kind": "delivery"`) |
|---|---|---|
| Answers | What should we do, in what order, what must the manager decide | What is now true, who did it, what it changed |
| `summary` | Your recommendation in one paragraph | The outcome in one paragraph, including what is not done |
| `asks` | Decisions the manager must make to start | Only what is the manager's alone to do or allow. Usually empty |
| `items` | Proposed tasks, known gaps, decisions | Tasks with worker, reviewer and rounds; gaps and how each ended; decisions; rulings |
| `stats` | Tasks, runs budgeted, sweep cap | Only numbers that pass the test under "What goes in" |
| `sections` | Plan diagram, risks, out of scope | Why Map first, before and after screenshots and the architecture change (always in); any other diagram or chart that passes that test |

In both kinds, `asks` never asks whether to close a gap. In a proposal, known gaps are listed as work included in the plan, not under out of scope.

## Steps

1. Make the folder: `<ledger>/reports/R-001/` (`ledger.py path` prints the ledger). Use one folder per report; versions accumulate inside it.
2. Write `report.json` there. Take item facts from `ledger.py list all --json` so the report and the ledger agree.
3. Render:
   ```bash
   python3 $CO/report.py render <ledger>/reports/R-001/report.json
   ```
   It prints `{"version": N, "html": ".../vN.html", ...}` and exits 2 with a list of problems if the data is invalid.
   In a delivery, first write who did what: `python3 $CO/agent_map.py <ledger>/reports/R-001` (see "Agents view").
4. Publish `vN.html` as a private artifact for the manager (the `publish_files` tool, served as `index.html`; republish the same artifact for later versions) and give them the link. A private artifact is not "publishing" in the sense reserved for the manager; sharing it wider is theirs to do. Without an artifact tool, give the file path.
5. `ledger.py log "R-001 v2 delivered"`.

## Updating a report

Edit the same `report.json` and render again. Do not start a new folder. The generator compares with the last version and marks each item, stat and section with "added in vN" or "changed in vN", marks a changed summary or list of asks, shows the previous value of changed fields, and lists removed entries. That only works if **ids stay stable**: use ledger ids (`T-014`, `G-031`, `D-006`) for items and fixed slugs (`s-latency`) for sections. Rendering unchanged data does not create a new version.

## report.json

```json
{
  "id": "R-003",
  "kind": "delivery",
  "title": "Note sharing delivered",
  "project": "acme-notes",
  "date": "2026-12-24",
  "summary": "The answer in one paragraph. Blank lines split paragraphs; a paragraph where every line starts with '- ' becomes a list; `code` and **bold** work.",
  "asks": [],
  "stats": [{"label": "Coverage", "value": "93%"}, {"label": "Gaps closed", "value": "12 of 12"}],
  "items": [
    {"id": "T-021", "kind": "task", "title": "Private notes no longer leak through share links",
     "priority": 1, "impact": "high", "status": "done",
     "owner": "codex", "reviewer": "opus", "size": 62, "tier": "top", "rounds": 2,
     "detail": "One or two sentences on the impact, in the manager's terms."},
    {"id": "G-031", "kind": "gap", "title": "Rate limit on the webhook route", "priority": 2, "impact": "high", "status": "closed", "owner": "sonnet", "reviewer": "codex", "rounds": 1},
    {"id": "D-006", "kind": "decision", "title": "Storage: SQLite kept", "priority": 3, "status": "decided", "flag": "was unclear", "note": "2 councils, 4 of 5 on the second"},
    {"id": "D-007", "kind": "ruling", "title": "Kept the existing date helper", "priority": 4, "detail": "Cost if wrong: one helper to swap later."}
  ],
  "sections": [
    {"id": "s-why", "title": "Why a private note no longer leaks", "why_map": {
      "why": "Anyone with the link could read a private note, because nothing checked the owner.",
      "lanes": ["API", "Store"],
      "nodes": [
        {"id": "open", "title": "Open a link", "lane": "API"},
        {"id": "check", "title": "Check the owner", "note": "before reading", "lane": "API", "state": "added", "why": "The route returned any note it found."},
        {"id": "read", "title": "Read the note", "lane": "Store", "state": "changed", "why": "It now takes the owner, so it cannot return another user's note."}],
      "edges": [{"from": "open", "to": "check", "label": "every time"}, {"from": "check", "to": "read", "label": "owner matches"}]}},
    {"id": "s-flow", "title": "How a note is shared now", "text": "One paragraph of context.",
     "mermaid": "sequenceDiagram\n  User->>API: share note\n  API->>Store: write share link"},
    {"id": "s-latency", "title": "Listing notes no longer slows down as notes grow",
     "chart": {"type": "line", "unit": "ms", "labels": ["100 notes", "1k", "5k", "10k", "20k"], "series": [{"name": "p95 before", "values": [40, 90, 310, 640, 1300]}, {"name": "p95 after", "values": [38, 41, 44, 43, 46]}]}},
    {"id": "s-settings", "title": "Settings screen",
     "shots": [{"label": "Share settings", "before": "shots/settings-before.png", "after": "shots/settings-after.png"}]}
  ]
}
```

Rules:
- `id`, `kind`, `title`, `summary` are required. Items and sections need `id` and `title`.
- Item `kind`: `task`, `gap`, `decision`, `ruling`. Items are sorted by `priority` (1 first), then `impact` (`high`, `medium`, `low`). Rank by impact to the project, not by the order work happened.
- `priority` is a number; `impact` is exactly `high`, `medium` or `low`. Anything else is rejected.
- `status` uses ledger words: `todo doing in-review changes-requested done parked` for tasks, `open fixing closed deferred` for gaps, `open decided ambiguous` for decisions.
- `flag` is a short red mark for what the manager must not miss: `ambiguous`, `not verified`, `needs you`, `blocked`.
- Screenshot paths are relative to `report.json`, must be PNG or JPEG files inside its folder (SVG is refused), at most 20 MB each, and are embedded in the HTML.
- Charts: `type` is `bar` or `line`; `labels` and each `values` list have the same length. Labels times series is at most 1000. Charts go in sections only.
- When very many asks change at once, the version diff may list some rewordings as removed and added, and it says so.

## Why Map

The Why Map proves each change with its reason: a diagram of the parts involved, what was added, changed or removed, and why. **Every delivery that changed something has one, as its first section**; `report.py` prints a `warning` when it is missing. A proposal may use one to show what would change.

- `why` (required): the problem that made the change necessary, in the manager's terms. Say what went wrong or was missing, not what you built.
- `lanes`: 1 to 5 areas, top to bottom (a service, a screen, a role). Each holds at least one node.
- `nodes`: at most 12, in reading order, because a phone shows them as a list in that order. `title` is two to four words, `note` a few more. `state` is `added`, `changed`, `removed` or `same` (the default). Every node that is not `same` needs its own `why`: one or two sentences with the fact behind it, taken from the task, gap or decision in the ledger. Never invent a reason; if the ledger has none, write "reason not recorded".
- `edges`: at most 24. `label` is one to three words. Leave `state` out: a line to or from an added or removed node takes that state. Set it only when that is wrong.
- Show only the parts that changed and what they touch. Several unrelated changes get one map each, highest impact first.

You give no positions. The page places the boxes and draws the lines.

## How it looks

The template is the "Coordinator Design Kit": up to 1920px wide, dark panels with the title above the content, and a switch for light. Orange is the only strong colour and always means something: what is asked of the manager, what was added, what is finished, what had to be repeated. Under the key figures, a delivery shows how much of its items is finished, from their `status`. The order is fixed: outcome and asks, key figures, your sections in the order you wrote them, then one ranked matrix with all items, then removed entries. A field you leave out leaves no band and no column. Status is always a glyph with its text.

- A plain `sequenceDiagram` becomes an interactive diagram: hover or step through the messages. One with anything beyond participants, messages and notes (`loop`, `alt`, activations, comments, `;` or `#`) is drawn by Mermaid, like every other diagram.
- Diagrams, charts and screenshots have an Expand button for fullscreen. A chart takes at most four series, one per colour; the generator rejects more.
- A changed summary and changed asks show their previous wording behind a "previous" disclosure; for asks, what was added, removed or reworded.
- Changed items, stats and sections show their previous values: short ones struck through, long text, diagram source and charts behind a "previous" disclosure. A replaced screenshot is named, not kept.

You do not style anything.

## Agents view

The **Agents** button, beside Light and Dark, opens a page over the report with how the work was made: every agent, what it did, its model, tokens and time, who checked it and what had to be repeated, as a network and as a constellation. "Back" returns to the report. Usage lives only there: **never put tokens, agents, elapsed time, models or vendors in `stats`**.

In a delivery, run this before the final render, with the same `--since` as `run_trace.py` if you gave it one:
```bash
python3 $CO/agent_map.py <ledger>/reports/R-001
```
It writes `agents.json` beside `report.json`, and `report.py` picks it up. It joins the measured agents with the ledger, so a review, its verdict, the fix that followed and the next review come out linked. This needs the labels of `references/routing.md` (`T-014 build`, `T-014 review`, `T-014 fix round 1`).

Then complete by hand only what it lists as missing: `did`, one line per agent with its result, taken from what that agent reported. A second run keeps those lines. You may also:
- correct `kind`: `coordinator scout vote build review fix integrate sweep other`;
- add the ids of the agents whose result it used to `from`;
- add a one-sentence `summary`.

Leave out what nobody recorded; the page says "not recorded" or "not measured". Never fill in a number, a verdict or a link you did not see. Without `agents.json`, `report.py` reads the agents of the current session by itself, in a proposal too, but their results are missing. For a report made in an earlier session, pass `--session`.

Name `owner` and `reviewer` of every item as in `MODELS.md` (`codex`, `sonnet`, `gemini/pro`).

## What goes in, what stays out

The report is top down and short. Every stat, section, diagram and chart must change what the manager decides or trusts. If one sentence or one stat says it, write that and stop. When in doubt, leave it out.

Three things are always in and skip this test: the **Why Map** of what changed, before and after **screenshots** of every screen that changed, and the **architecture diagram**, before and after, for any infrastructure or structural change.

- A **chart** only when the shape across several points is the message: a trend, a spike, a comparison a sentence cannot hold. "Review findings by round" with 3 then 0 is not a chart; write "Review found 3 problems, all fixed."
- A **sequence diagram** when the order of calls is the point.
- A **flow diagram** only when the new path has branches or states a sentence cannot hold.

Leave out worker transcripts, file lists and anything the manager can open in the ledger.

Mermaid text is drawn by the page. Keep diagrams under about 12 nodes; split larger ones. Labels: a word or three.

## Architecture record

You do not own the architecture, but you own knowing what it is. `ARCHITECTURE.md` in the ledger is a dated record, newest entry last:

````markdown
## 2026-12-24 — Share links added (T-021, commit abc1234)
What changed and why, in three lines.
```mermaid
graph LR
  Route --> ShareService --> Shares[(share_links)]
```
````

- Add an entry whenever a task adds or removes a service, table, queue, external system or deployment unit.
- Never edit an old entry. A new dated entry supersedes it.
- The same diagram goes into the delivery report as a section.
- An infrastructure change without an entry is a harness gap.
