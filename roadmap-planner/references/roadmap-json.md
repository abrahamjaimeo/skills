# roadmap.json

The only file you write. Required: `id`, `title`, `summary`, `overview` and `items` (at least one, each with `id`, `title`, `duration`). Everything else is optional; leave a field out rather than filling it with a placeholder.

## Top level

| Field | Meaning |
|---|---|
| `id` | Stable identifier of this roadmap, for example `acme-2027`. Required. |
| `title` | Heading of the report. Required. |
| `summary` | Your recommendation in one paragraph. Required. |
| `overview` | The top-down view, shown first on the page, below. Required. |
| `project` | Project name. |
| `date` | Date of this version, `YYYY-MM-DD`. |
| `lang` | `en` (default) or `es`. Changes the fixed labels and date formats only; write your text in that language yourself. |
| `mode` | `given` or `explore`. |
| `asks` | List of decisions the reader must make. |
| `start` | Date the plan begins, `YYYY-MM-DD`. Without it the report uses relative labels (Week 1, Week 2) and no dates. |
| `unit` | `day` (working days, Monday to Friday), `week` (default) or `month` (calendar). Every date shown is a working day: a week or month ends on its last Monday to Friday, and the next item starts on the following one. |
| `capacity` | How many items can run at once. Default 1. |
| `guidelines` | List of the user's rules for the plan, as strings. |
| `goals` | List of goals, below. |
| `items` | List of work items, below. Required. |
| `milestones` | List of milestones, below. |
| `later` | What is not in the plan, below. |
| `assumptions` | List of what you assumed, as strings. |

## overview

The reader sees this before anything else: what is being built and where it sits.

| Field | Meaning |
|---|---|
| `headline` | What will be delivered and for whom, one or two sentences. Required. |
| `fits` | Where this sits in the product or system. A roadmap for one module says what it plugs into. Required. |
| `use_cases` | List of 1 to 8 short strings. Required. |
| `parts` | List of 2 to 12 objects, drawn as the Why Map, below. |
| `links` | List of at most 24 objects, drawn as arrows between parts: `from` and `to` (ids in `parts`, different, required), `label` (one to three words). One link per pair and direction. |
| `why` | The problem that makes this plan necessary, one or two sentences. Required with `parts`; shown above the map. |

### Why Map

The diagram of how the parts connect and why each one is there. You give the parts and the links; the page places the boxes and draws the lines, from left to right: one part after another goes to the right, parts that work side by side share a column, and a part with several links shows them all. The reader can fold it.

**Not the whole architecture.** Only the parts this roadmap adds or changes and the existing parts they connect to directly. The script refuses a part with no link to a new or changed one. Stay high level: usually 4 to 7 big parts; merge small ones that do one job.

| Field of a part | Meaning |
|---|---|
| `id` | Unique. Required. |
| `label` | Two to four words. Required. |
| `note` | A few words on what it does. |
| `new` | `true` for a part this roadmap adds. |
| `changed` | `true` for an existing part this roadmap changes. Not together with `new`. |
| `why` | Why the plan adds or changes it: one or two sentences. Required for a `new` or `changed` part. |

Write a link for **every** direct connection between two parts, in the direction the data or the request goes, so the reader sees what runs in series, what runs in parallel and what feeds or uses several. If A calls B and C, that is two links; do not chain them as A to B to C. Label a link with what passes through it. Take each `why` from the user or the project and never invent one. Name the concrete fact: what fails, is missing or is asked for today. "The plan needs it" fits any part, so it is not a reason; the script refuses the same reason on two parts. It answers "why does the plan need this part"; the `why` of an item answers "why build it now". Do not repeat `summary` in it.

## goals

| Field | Meaning |
|---|---|
| `id` | Referred to by an item's `goal`. |
| `title` | The outcome wanted. |
| `measure` | How anyone would know. Only a number the user or the evidence gave you. |

## items

| Field | Meaning |
|---|---|
| `id` | Short stable slug. Required, unique. Never rename it: versions are compared by id. |
| `title` | What is delivered. Required. |
| `duration` | Whole number, 1 or more, in `unit`. An estimate. One without evidence is stated in `assumptions`. Required. |
| `goal` | A goal `id`. |
| `track` | Group name; the Gantt groups rows by it. |
| `why` | Why it is in the plan. |
| `done_when` | An observable condition that closes it. |
| `priority` | 1 is most important. Written and shown as you set it; see Schedule below for how a prerequisite is ordered. |
| `impact` | `high`, `medium` or `low`. |
| `confidence` | `high`, `medium` or `low`: how sure we are that the item is needed and understood. It says nothing about the duration. |
| `needs` | Ids of items that must finish first. Only real dependencies, not preferences. |
| `status` | `planned`, `in-progress` or `done`. |
| `progress` | For an item with progress: what is finished, what is missing and who or what says so, for example `Report R-003 v2: T-021 and T-022 done; the export is missing`. |
| `source` | `given` (the user named it) or `proposed` (you added it). |
| `at` | 0-based offset in units from the start that pins the item: `0` is the first unit. For the real start of started work, an outside date or, when updating, to keep planned work out of the past. It is an exact start, not "not before". |
| `risk` | What could go wrong. |
| `evidence` | What the item and its estimate rest on: a file, commit, issue, link or the user's words. |

## milestones

| Field | Meaning |
|---|---|
| `id` | Unique. |
| `title` | Short name. |
| `needs` | Item ids. The milestone's date is when the last one ends. |
| `outcome` | What someone can observe then. |
| `due` | Target date, `YYYY-MM-DD`. Late when the computed date is after it. An error without `start` or without `needs`. |

## later

| Field | Meaning |
|---|---|
| `id` | Short slug. |
| `title` | The idea. |
| `reason` | Why it is not in the plan. |

## agents

Who did the work, for the page behind the **Agents** button. `render` fills it from the Claude Code session: you, with your model, tokens and time, and every agent you started for this roadmap. It adds them to `vN.json`, never to this file. Alone, write nothing here. If you started agents, write one entry for each with the description you gave it as `name`, so that its result (`did`), review `verdict` and links are added to what was measured; `render` names those still without one in `agents_without_result`. Add in full what the session cannot show, such as a run of another vendor. Never put usage anywhere else in the roadmap, and never invent a number or a link.

```json
"agents": {
  "summary": "Optional, one sentence.",
  "agents": [
    {"id": "main", "name": "Roadmap Planner", "kind": "coordinator", "model": "opus", "did": "Chose 9 of 23 findings and ordered them."},
    {"id": "s1", "name": "Code", "kind": "scout", "model": "haiku", "tokens": 210000, "minutes": 3, "parent": "main", "did": "Found 3 half-built modules."},
    {"id": "r1", "name": "Plan review", "kind": "review", "model": "sonnet", "parent": "main", "from": ["s1"], "task": "plan", "round": 1, "verdict": "changes", "did": "A prerequisite was missing."}
  ],
  "tasks": [{"id": "plan", "title": "Order of the roadmap"}]
}
```

- `id`, `name` and `kind` are required. `kind`: `coordinator scout vote build review fix integrate sweep other`. The first `coordinator` is you.
- `parent` is who started it; `from` lists the agents whose result it used; both hold ids from this list.
- `verdict` is `pass` or `changes`, only for a review. `state` is `failed` or `unfinished`, only when it was.
- Give a review, the fix after it and the next review the same `task`, with `round` 1, 2, 3: the page then draws the repetition.
- `vendor` only when it is not Claude (`codex`, `gemini`).

## What the script computes

Never write these.

- **Schedule**: prerequisites first, then `capacity`. An item is ordered by the best `priority` (then `impact`) among itself and everything that depends on it, directly or not; remaining ties go by order in the file. So never raise a prerequisite's `priority` to move it forward. Same input, same result.
- **Lanes**: each item gets one of `capacity` lanes.
- **Slack**: how many units an item can slip without moving the end, counting both what depends on it and the next item in its lane. **Critical** means slack 0.
- **Waves**: wave 1 has no prerequisites; wave n has a longest prerequisite chain of n items.
- **Milestone date and lateness.**
- **Progress**, in `progress`: how many items are done, in progress and planned, and `percent_done`, the share of the total duration that belongs to done items.
- **Doubts**, in `doubts`, only when there are any: a done item whose prerequisite is not done; and, with `start` and `date`, a planned item in the past, an item in progress whose duration is over, or progress dated in the future.

## Errors

`check` and `render` exit with code 2, list every problem on stderr and write nothing.

| Problem | Meaning and fix |
|---|---|
| Missing required field | Add `id`, `title`, `summary`, `items`, or an item's `id`, `title`, `duration`. |
| Missing or invalid overview | Add `overview` with `headline`, `fits` and `use_cases` (1 to 8 strings). `parts` needs 2 to 12 objects with unique ids, each with a `why` when `new` or `changed`. With `parts`, `overview.why` is required. |
| Part with no link to a new or changed part | Add the missing link, or leave the part out: the Why Map shows only what the roadmap touches. |
| Unknown part | A link's `from` or `to` is not an id in `parts`, or both are the same part. |
| Invalid value | For example a `duration` that is not a whole number of at least 1, or a value outside the lists above. |
| Unknown id | A `needs` entry names a missing item, or `goal` a missing goal. |
| Duplicate id | Two entries in one list share an id, or `needs` repeats one. |
| Size limit | At most 300 entries per list, `capacity` 100, and 2000 units of schedule. |
| Cycle | Items need each other; the message names the path. Remove the link that is not real, or split one item. |
| Pin before a prerequisite ends | An `at` starts an item too early. Move the pin. If started work really overlapped, remove that `needs` link. |
| Pin over capacity | More pinned items run at once than `capacity` allows. Move a pin to the nearest valid offset; for started work, record the real start in `assumptions`. |
| `due` without `start` | Add `start` or remove `due`. |
| `due` without `needs` | Name the items the milestone waits for, or remove `due`. |

## Example

```json
{
  "id": "acme-2027",
  "title": "Acme Notes 2027",
  "project": "acme-notes",
  "date": "2026-12-25",
  "lang": "en",
  "mode": "given",
  "summary": "Build accounts first, then sharing. Mobile waits until sync exists.",
  "overview": {
    "headline": "Notes that a small team can share.",
    "fits": "Adds accounts and sharing on top of the existing note editor.",
    "use_cases": ["Sign in and see only your notes", "Open a note a teammate shared"],
    "why": "Notes belong to nobody, so a team cannot use them together.",
    "parts": [
      {"id": "editor", "label": "Note editor"},
      {"id": "accounts", "label": "Accounts", "new": true, "why": "Without an owner, a note cannot be private."},
      {"id": "sharing", "label": "Share links", "new": true, "why": "It is how a teammate opens a note."}
    ],
    "links": [
      {"from": "editor", "to": "sharing", "label": "share action"},
      {"from": "accounts", "to": "sharing", "label": "who may open"}
    ]
  },
  "asks": ["Confirm that only one developer works on this"],
  "start": "2027-01-04",
  "unit": "week",
  "capacity": 1,
  "guidelines": ["One developer", "Sharing before mobile"],
  "goals": [
    {"id": "g-share", "title": "Teams use it together", "measure": "30% of notes shared"}
  ],
  "items": [
    {"id": "accounts", "title": "User accounts", "goal": "g-share", "track": "Platform",
     "why": "A shared note needs an owner", "done_when": "A user signs in and sees only their notes",
     "priority": 1, "impact": "high", "confidence": "low", "duration": 3,
     "status": "planned", "source": "proposed", "risk": "Existing notes have no owner"},
    {"id": "share-links", "title": "Share a note by link", "goal": "g-share", "track": "Product",
     "why": "Asked for by the user", "done_when": "A second user opens a shared note",
     "priority": 2, "impact": "high", "confidence": "medium", "duration": 3, "needs": ["accounts"],
     "status": "planned", "source": "given", "evidence": "User request"},
    {"id": "security-review", "title": "External security review", "track": "Platform",
     "why": "Sharing exposes private data", "done_when": "Findings are written and triaged",
     "priority": 3, "impact": "medium", "confidence": "medium", "duration": 1, "needs": ["share-links"],
     "status": "planned", "source": "proposed", "at": 7}
  ],
  "milestones": [
    {"id": "m-beta", "title": "Team beta", "needs": ["share-links"],
     "outcome": "Five teams have opened a shared note", "due": "2027-03-01"}
  ],
  "later": [
    {"id": "mobile", "title": "Mobile app", "reason": "Needs sync first"}
  ],
  "assumptions": ["Durations are estimates, not measured"]
}
```
