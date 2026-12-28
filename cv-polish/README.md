# cv-polish

An agent skill that audits and polishes a senior general CV. It extracts atomic facts from your existing CV, interviews you in chat to close gaps and confirm every claim before drafting, and renders an exact one-page, ATS-parseable PDF alongside a self-contained HTML diff of every change. It refuses to invent numbers or credentials and does not tailor to individual job postings.

## Requirements

- Claude Code. Other agents that load `SKILL.md` skills may work.
- Python 3.9 or newer, with `reportlab` (`reportlab<5` on Python 3.9) and `pypdf`. Run via `uv` without touching system Python, or in a virtual environment.
- Optional: `pdftoppm` (from Poppler) to convert the rendered PDF to a PNG for visual review when the host has no built-in PDF viewer.

## Install

```bash
npx -y skills add abrahamjaimeo/skills --skill cv-polish --agent claude-code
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
uv run --with "reportlab<5" --with pypdf python scripts/cv.py init /path/to/workspace
uv run --with "reportlab<5" --with pypdf python scripts/cv.py check /path/to/workspace
uv run --with "reportlab<5" --with pypdf python scripts/cv.py render /path/to/workspace
uv run --with "reportlab<5" --with pypdf python scripts/cv.py diff /path/to/workspace
```

The workspace file contract is in [references/workspace-files.md](references/workspace-files.md). The senior CV guidelines are in [references/best-practices.md](references/best-practices.md).

## Limits

- Builds one general senior CV; tailoring to specific job postings, scoring fit and cover letters belong to `job-hunt`.
- Enforces an exact one-page limit: when content overflows the font floor, items are trimmed explicitly rather than shrunk below readable size.
- Refuses unconfirmed facts or estimated numbers; declined metrics or gaps stay omitted.
- Labels in the HTML diff support English (`en`) and Spanish (`es`).

## Development

```bash
uv run --with "reportlab<5" --with pypdf python -m unittest discover -s scripts -p 'test_*.py'
```

## License

MIT. See [LICENSE](LICENSE).
