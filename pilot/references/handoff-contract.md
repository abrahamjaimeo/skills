# Flight-plan ↔ Pilot contract (one living document)

This defines how a plan produced by the **flight-plan** skill is executed by the
**pilot** skill. There is no second artifact and no embedding step: both skills
work on **the same plan JSON**, rendered to **the same HTML file** by
flight-plan's `build_plan.py`. Flight-plan authors the planning fields; the
pilot adds execution state to the same JSON and re-renders the same HTML. As
long as both sides honor the field ownership below, the document stays coherent
from first draft to final mission report.

## One artifact, updated in place

1. flight-plan writes `plan.json` and renders `plan.html`.
2. The requester reviews; while anything is unconfirmed the top banner is red
   (*Not ready to execute — awaiting confirmation*, open items listed inside).
3. On explicit approval, `awaiting_approval` clears, `execution` is filled in,
   and the banner flips green (*Ready to execute*, with summary + systems).
4. The pilot executes: it updates `plan.json` — `checked` / `result` per
   breakdown piece, plus the `mission` section — and re-runs
   `build_plan.py plan.json plan.html` after each meaningful step, so the one
   HTML always shows live progress and, at the end, the full mission report as
   a tab.

## Fields owned by flight-plan (planning state)

| Field | Type | Meaning |
| --- | --- | --- |
| `title` | string or `{lang: string}` | Plan title |
| `languages` | list of codes | Languages shown; first is default (defaults to `["en","es"]`) |
| `complexity` | **string** `Low` \| `Medium` \| `High` | Overall t-shirt size of the whole plan |
| `goals` | list of text | What the work is trying to achieve |
| `success` | list of text | Checkable success criteria |
| `scope.summary` | text | One or two sentences framing the work |
| `scope.outputs` | list of text | Concrete artifacts |
| `scope.outcomes` | list of text | What those artifacts enable |
| `scope.assumptions` | list of text | Stated assumptions |
| `scope.open_questions` | list of text | Pending confirmations — rendered inside the red top banner |
| `awaiting_approval` | bool | Drives the red/green top banner (with `open_questions`) |
| `execution.summary` | text | How the plan will be executed (shown in the green banner) |
| `execution.systems` | list of `{name, kind, detail?}` | Systems the execution touches — database, repo (+branch), service |
| `breakdown` | list of pieces | The work, split up |
| `breakdown[].id` | string | Stable piece id (the join key) |
| `breakdown[].title` | string or `{lang}` | Piece name |
| `breakdown[].size` | **string** `Low` \| `Medium` \| `High` | Piece complexity |
| `breakdown[].depends_on` | list of ids | Pieces that must finish first |
| `breakdown[].detail` | string or `{lang}` | What "done" means |
| `behavior.current.steps` | list of steps | Today's behavior flow |
| `behavior.new.steps` | list of steps | Post-plan behavior flow |
| `behavior.*.steps[]` | `{id, title, depends_on, state}` | `state` ∈ `unchanged` / `new` / `changed` / `removed` |

Any text value may be a plain string (shown in every language) or a `{lang: str}`
map. The planning state deliberately has **no** time/duration fields and **no**
model assignments — those exist only inside `mission`, which is pilot-owned.

## Fields owned by the pilot (execution state, same JSON)

| Field | Type | Meaning |
| --- | --- | --- |
| `breakdown[].checked` | bool | Piece completed — renders the checkbox ticked |
| `breakdown[].result` | text | What the piece produced — fills that piece's expandable Result area |
| `mission.complexity` | `{score: 0–100, rationale}` | Pilot's numeric scoring (distinct from the plan's t-shirt size) |
| `mission.plan` | list of `{id, title, model, rationale, status, result, detail, iterations}` | Per-piece execution: model, status, re-iterations |
| `mission.plan[].status` / `iterations[].outcome` | `planned` / `running` / `accepted` / `reiterated` / `escalated` / `done` / `blocked` | Rendered as colored badges |
| `mission.final` | `{summary, deliverables, model_credits}` | The delivered result |

The pilot maps each `mission.plan[]` item to a `breakdown[]` piece **by `id`**.
When `mission` is present the builder renders it as the **Mission report** tab
of the same document (and forces the tabbed layout).

## Compatibility matrix

| Concern | flight-plan | pilot | Status |
| --- | --- | --- | --- |
| Artifact | authors `plan.json` + `plan.html` | updates the same two files | One living document |
| Localization | `{en,es}` maps | `{en,es}` maps | Identical — compatible |
| `languages` / `layout` / `awaiting_approval` | same convention | same convention | Compatible |
| Piece ids | `breakdown[].id` | `mission.plan[].id` + `breakdown[].checked/result` join | Shared key — compatible |
| Complexity | string (t-shirt) at top level | object (0–100 score) inside `mission` | Different fields, no collision — intentional |
| Work items | `breakdown` (+size, +deps) | `checked`/`result` on the same pieces, models in `mission.plan` | Coexist; join by id |
| Times / durations | absent | absent | Compatible |
| Model assignment | absent | present, inside `mission` only | Pilot-only — by design |

## Guarantees

1. The pilot never rewrites planning fields — goals, success, scope, sizes,
   dependencies, and behavior stay exactly as the requester approved them.
   Execution lives only in `checked`, `result`, and `mission`.
2. Both sides render with the same builder (`build_plan.py`), so the document
   never forks into a "plan version" and a "report version."
3. Neither side assigns times. Models appear only inside `mission`.
4. The top banner always tells the truth: red with the open items while any
   confirmation is pending, green with the execution surface once approved.

## Rules that keep it compatible (do not break)

- Don't rename flight-plan's fields — they are the contract surface.
- Keep top-level `complexity` a **string** and `mission.complexity` an
  **object**; they are different concepts and must not be merged.
- Join `breakdown` pieces to `mission.plan` items by `id`.
- Keep the localization convention (`{en,es}` maps) identical in both.
- Never author `mission`, `checked`, or `result` at planning time; never edit
  goals/success/scope/sizes at execution time (a real scope change goes back
  through the requester and re-opens the banner).
