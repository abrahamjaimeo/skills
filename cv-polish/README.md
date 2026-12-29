# cv-polish

An agent skill that audits and polishes a senior general CV. It extracts atomic facts from your existing CV, interviews you in chat to close gaps and confirm every claim before drafting, and renders an exact one-page, ATS-parseable PDF alongside a self-contained HTML diff of every change. It refuses to invent numbers or credentials and does not tailor to individual job postings.

## How it works

Nothing is drafted until you have confirmed the facts. The script checks that rule, so it does not depend on the agent remembering it. Yellow is a step where you take part, green is a file.

```mermaid
flowchart TB
    cv["Your CV: PDF, DOCX or text"] --> original[/"original.md<br/>The text, word for word"/]
    original --> facts[/"facts.json<br/>One claim per entry, with its quote"/]
    facts --> audit["<b>Audit</b><br/>Compare with senior CV practices"]
    audit --> gaps[/"gaps.json<br/>What is missing or contradictory"/]
    gaps --> interview{"<b>Interview</b><br/>You answer up to 4 questions at a time"}
    interview -->|"Blocking gaps left"| interview
    interview --> readback{"<b>Read-back</b><br/>You confirm or correct every fact"}
    readback --> gate{"Script: <b>check</b>"}
    gate -->|"Something is open or unconfirmed"| interview
    gate -->|"Passes"| write[/"cv.json<br/>Every line cites confirmed facts"/]
    write --> render["Script: <b>check</b>, then <b>render</b>"]
    render -->|"Breaks a rule or does not fit on one page"| write
    render --> pdf[/"first_last_cv.pdf"/]
    pdf --> diff["Script: <b>diff</b>"]
    diff --> html[/"first_last_cv_changes.html"/]

    classDef file fill:#dcfce7,stroke:#16a34a,color:#111827
    classDef you fill:#fef3c7,stroke:#d97706,color:#111827
    class original,facts,gaps,write,pdf,html file
    class interview,readback you
```

### How a claim gets into the CV

Each line of the new CV can be traced back to something your CV said or something you said.

```mermaid
flowchart TB
    source["Your CV, your answer or another file of yours"] -->|"quoted word for word"| unconfirmed["<b>Fact: unconfirmed</b>"]
    unconfirmed --> you{"You, in the read-back"}
    you -->|"That is right"| confirmed["<b>Fact: confirmed</b>"]
    you -->|"Wrong or not needed"| rejected["<b>Fact: rejected</b><br/>Cannot be used"]
    confirmed --> line["<b>Line in the CV</b><br/>Its numbers must appear in the facts it cites"]
    line --> change["<b>Entry in the change report</b><br/>Before, after, reason and quote"]

    classDef you fill:#fef3c7,stroke:#d97706,color:#111827
    classDef bad fill:#fee2e2,stroke:#dc2626,color:#111827
    classDef good fill:#dcfce7,stroke:#16a34a,color:#111827
    class you you
    class rejected bad
    class confirmed,line,change good
```

For example, if you say "I led 12 engineers", the CV can say "Led 12 engineers". It cannot say "Led 15 engineers", and it cannot add a result you did not give.

### When you do not have the answer

| Topic | If you do not know |
|---|---|
| Target role and market, contact details, employer, titles and dates, contradictions | It needs an answer before going on |
| Results of a role, employment gaps, education, current tools | You can decline. The CV leaves it out and nothing is made up |
| A figure you remember only roughly | You give the figure and the CV marks it as approximate |

### What each command refuses

| Command | Refuses |
|---|---|
| `check` | Open gaps, unconfirmed facts, a number that is not in its fact, a photo, a street address, graduation years, date of birth, marital status, national ID |
| `render` | A CV that does not fit on one page at 9 pt. It says how many lines to cut, and cuts nothing by itself |
| `diff` | A line of the old CV or an item of the new one that no change explains |

## Requirements

- Claude Code. Other agents that load `SKILL.md` skills may work.
- Python 3.9 or newer, with `reportlab` 4.5.1 and `pypdf` 6.21.4. Run via `uv` without touching system Python, or in a virtual environment.
- Optional: `pdftoppm` (from Poppler) to convert the rendered PDF to a PNG for visual review when the host has no built-in PDF viewer.

## What it runs, writes and sends

- **Runs:** `scripts/cv.py`, on your machine. `uv` or `pip` downloads `reportlab` and `pypdf` from PyPI the first time.
- **Writes:** only in a workspace folder outside any repository, such as `~/cv-polish/<name>`.
- **Sends:** the script sends nothing. Your CV is read by Claude in your own session, like any file you open there.

## Install

```bash
npx -y skills add abrahamjaimeo/skills --skill cv-polish --agent claude-code
```

Or as a Claude Code plugin:

```
/plugin marketplace add abrahamjaimeo/skills
/plugin install cv-polish@abrahamjaimeo-skills
```

Or copy the `cv-polish/` folder of [abrahamjaimeo/skills](https://github.com/abrahamjaimeo/skills) into `~/.claude/skills/`.

## First use

In English:

> Polish my CV at ~/Documents/my_cv.pdf and find any gaps.

Or in Spanish:

> Mejora mi CV (~/Documents/mi_cv.pdf) y dime qué huecos tiene.

It creates a workspace folder outside any git repository, extracts your CV verbatim, audits it against senior CV best practices, and interviews you in small batches before drafting anything. After you confirm the read-back of all facts, it generates `<first_last>_cv.pdf` and `<first_last>_cv_changes.html`.

## What you get

- **`<first_last>_cv.pdf`**: one general senior CV, exact one page, single column, text-selectable, no photo, no street address, no graduation years.
- **`<first_last>_cv_changes.html`**: self-contained, mobile-friendly diff with summary counts, word-level before/after highlights, reasons, source quotes for new information, and a list of removed items.

The script can also be run by hand without touching the system Python:

```bash
uv run --with "reportlab==4.5.1" --with "pypdf==6.21.4" python scripts/cv.py init /path/to/workspace
uv run --with "reportlab==4.5.1" --with "pypdf==6.21.4" python scripts/cv.py check /path/to/workspace
uv run --with "reportlab==4.5.1" --with "pypdf==6.21.4" python scripts/cv.py render /path/to/workspace
uv run --with "reportlab==4.5.1" --with "pypdf==6.21.4" python scripts/cv.py diff /path/to/workspace
```

The workspace file contract is in [references/workspace-files.md](references/workspace-files.md). The senior CV guidelines are in [references/best-practices.md](references/best-practices.md).

## Limits

- Builds one general senior CV; tailoring to specific job postings, scoring fit and cover letters belong to `job-hunt`.
- Enforces an exact one-page limit: when content overflows the font floor, items are trimmed explicitly rather than shrunk below readable size.
- Refuses unconfirmed facts or estimated numbers; declined metrics or gaps stay omitted.
- Labels in the HTML diff support English (`en`) and Spanish (`es`).

## Development

```bash
uv run --with "reportlab==4.5.1" --with "pypdf==6.21.4" python -m unittest discover -s scripts -p 'test_*.py'
```

## License

MIT. See [LICENSE](LICENSE).
