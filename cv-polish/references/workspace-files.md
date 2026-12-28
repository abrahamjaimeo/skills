# Workspace files

One folder per person, outside any repository. `scripts/cv.py` reads these files and refuses to go on when one breaks a rule. All JSON is UTF-8.

| File | Written at | Holds |
|---|---|---|
| `config.json` | `init`, then intake | Settings and the user's confirmation |
| `original.md` | Intake | The CV text, word for word |
| `facts.json` | Intake, interview | One atomic fact per entry |
| `gaps.json` | Audit, interview | What is missing and how it was closed |
| `cv.json` | After the gate passes | The new CV, every item tied to facts |
| `changes.json` | After the PDF renders | Every original line and every new item, explained |

Outputs: `<first_last>_cv.pdf` and `<first_last>_cv_changes.html`, stamped with the `cv-polish` marker (`Creator` in PDF metadata, `<meta name="generator" content="cv-polish">` in HTML). The name comes from `cv.json`, lowercase, without accents, words joined by `_`. `render` and `diff` never overwrite a file they did not make: if the output path exists without the `cv-polish` marker, they stop with a problem line naming the file and asking to move or rename it, and write nothing.

## config.json

```json
{"paper": "A4", "cv_language": "en", "chat_language": "es", "readback_quote": ""}
```

- `paper`: `A4` or `Letter`. `cv_language`: `en`, `es` or `fr`. `chat_language`: `en` or `es`. `init` writes all three empty, and the gate fails until each is set.
- `readback_quote`: the user's own words confirming the facts you read back. Empty until they do, and the gate fails while it is empty.

## facts.json

```json
[{"id": "F-001", "text": "Led a team of 12 engineers at Acme", "source": "user", "status": "confirmed",
  "quote": "éramos 12 ingenieros a mi cargo", "topics": ["role_results"], "role": "R-1"}]
```

- `source`: `cv`, `user` or `file` (from the user's other files, such as older CVs, a LinkedIn export or a ledger). `status`: `unconfirmed`, `confirmed` or `rejected`.
- `file` and `entry`: allowed only with `source: "file"`. `file` (required with `source: "file"`) is the file name; `entry` (optional) is an id inside that file. No other source accepts `file` or `entry`.
- `quote`: never empty. With source `cv` it must appear in `original.md` (line breaks and extra spaces do not count). With source `file` it is the text in that file.
- `topics` (optional): topics this fact covers. `role` (optional): the role it belongs to, `R-1`, `R-2`...
- `approximate` (optional): `true`, set only when the user gave the figure and called it approximate.
- The gate fails while any fact is still `unconfirmed`: confirm it or reject it.

## gaps.json

```json
[{"id": "G-001", "topic": "role_results", "role": "R-1", "question": "What changed while you led the team?",
  "severity": "blocking", "status": "declined", "answer": "no tengo el número", "fact_ids": []}]
```

- `severity`: `blocking` or `optional`. `status`: `open`, `answered` or `declined`.
- `answer`: the user's own words, required once the gap is closed.

Always-blocking topics. Each needs a closed gap, or a confirmed fact that lists it in `topics`:

| Topic | Covers | Can be declined |
|---|---|---|
| `target_role` | Role family and level | no |
| `target_market` | Market and CV language | no |
| `contact` | Contact line | no |
| `role_identity` | Employer, title and dates, for every role shown | no |
| `role_results` | Results and scope, for every role shown | yes |
| `employment_gaps` | Gaps of 6 months or more | yes |
| `contradictions` | Dates, titles or numbers that disagree | no |
| `education` | Education | yes |
| `current_tools` | Tools used today | yes |

- A gap on one of these topics is always `blocking`. A topic whose gap entry already produced a problem line (still `open`, or wrongly `declined`) is not reported again as uncovered.
- `employment_gaps` and `contradictions` always need a gap entry, never only a fact: when the audit finds none, ask the user to confirm the timeline.
- `role_identity` and `role_results` are per role: they need a `role`, and every role in `facts.json`, `gaps.json` or `cv.json` must be covered. A role whose facts are all rejected is not shown and needs nothing.

## cv.json

An **item** is `{"text": "...", "fact_ids": ["F-001"]}`.

```json
{
  "name": item, "contact": [item], "headline": item, "summary": item,
  "impact": [item],
  "experience": [
    {"role": "R-1", "title": item, "employer": item, "location": item, "dates": item, "about": item, "bullets": [item]},
    {"break": item, "dates": item}
  ],
  "earlier_career": item,
  "skills": [item], "education": [item], "certifications": [item], "publications": [item], "languages": [item]
}
```

- Optional: `impact`, `location`, `about`, `earlier_career`, `certifications`, `publications`, `languages`. `education` may be left out only when its gap was declined. No other keys are accepted.
- `about` (what the employer does, why the person was hired) renders in one line under the role header, before the bullets.
- An `experience` entry may instead be a career break `{"break": item, "dates": item}` and nothing else (no `role`, `title`, `employer` or `bullets`); it renders as one line with its dates, in the order given, counts as items for `changes.json`, and needs no role coverage.
- `publications` follows the same rules as `certifications`, rendered after it (`Publications` / `Publicaciones` / `Publications`).
- `skills`: one item per skill prints joined on wrapped lines. To group them, write up to 3 items as `Label: skill, skill`, each citing the facts of all its skills; each prints on its own line. Do not mix both forms. `languages` always print on one line.
- Every item cites at least one fact, and every cited fact is `confirmed`.
- Every number in an item appears in a fact it cites. `1,200,000`, `1.200.000`, `1 200 000` (regular, no-break or narrow no-break spaces), `$1.2M`, `1.2M€`, `1,2 million` and `1.2 million` are the same number; so are `600 000` and `600 k€`, `2 mille` and `2000`, `2 milliards`, `2 Md€`, `2 Mds€` and `$2B`, and `30%` and `30 %`.
- When a cited fact has `"approximate": true`, an item stating its number must carry an approximation marker (`about`, `around`, `approximately`, `~`, `aprox.`, `cerca de`, `alrededor de`, `environ`, `près de`, `autour de`) right before it, or a directional bound (`<`, `under`, `less than`, `fewer than`, `menos de`, `moins de`; `>`, `over`, `more than`, `más de`, `plus de`) when a cited approximate fact gives that number with a bound in the same direction. Each number needs its own marker.
- `name`, `title` and `employer` appear word for word in a cited fact (letter case aside). A translated or standardised title is a claim: the user confirms it, and it becomes a fact.
- Refused: any photo or image, a street address, any year in `education`, and date of birth, marital status or national ID — whether as a key or as a label inside an item.

## changes.json

```json
[{"type": "changed", "section": "Experience", "before": "Responsible for managing the team",
  "after": "Led 12 engineers", "reason": "Scope instead of a duty", "fact_ids": ["F-001"]}]
```

- `type`: `changed`, `added`, `removed` or `kept`. `added` has an empty `before`; `removed` has an empty `after`; in `kept` both are the same.
- `before` and `after` can hold several lines separated by `\n`. Every non-blank line of `original.md` is a line of some `before`, and every item text in `cv.json` is a line of some `after`. Lines that exist in neither file are refused.
- Original section headings (such as `Experience`) match the rendered section names in any language (`EXPERIENCE`, `EXPERIENCIA`, `EXPÉRIENCE`), may be `kept` without being in `cv.json` when that section is rendered, and count in no total. A heading of a dropped section is also left out of the counts.
- `reason` is required except in `kept`. `fact_ids` is required in `changed` and `added`, and cites confirmed facts only.
- In `<first_last>_cv_changes.html`, `changed` entries that differ only by bullet marks, separators, line wraps or a section heading alone on its line are labeled `Format only` (`Solo formato`), counted apart from `Changed` (`Modificado`), and highlight no words. The word diff splits punctuation from words while keeping tokens such as `C++`, `C#`, `Node.js`, `50%`, emails and URLs whole. Each quoted `user` answer shows the question from the `gaps.json` entry whose `fact_ids` holds that fact (or the fact's `text` when no gap holds it); `file` quotes keep their file name under `From your files` / `De tus archivos`.
