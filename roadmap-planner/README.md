# roadmap-planner

An agent skill that makes roadmaps. Give it the roadmap you want plus your guidelines, or tell it to explore and it proposes ideas and decides what matters most. Either way you get a `roadmap.json` and an HTML report with the schedule computed from it. It plans only: it does not build, create tickets or publish.

## Requirements

- Claude Code. Other agents that load `SKILL.md` skills may work.
- Optional: to explore with Gemini, the [coordinator](../coordinator/) skill installed next to this one and Google's `agy` CLI.
- Python 3.9 or newer, standard library only.

## Install

```bash
npx -y skills add abrahamjaimeo/skills --skill roadmap-planner --agent claude-code
```

Or copy the `roadmap-planner/` folder of [abrahamjaimeo/skills](https://github.com/abrahamjaimeo/skills) into `~/.claude/skills/`.

## First use

Give it the roadmap:

> Make me a roadmap: share notes by link, then a mobile app, then user accounts. One developer, starting January 4.

It keeps your items and priorities, adds missing prerequisites marked as proposed, and tells you where your order cannot work: a prerequisite is scheduled ahead of what needs it.

Or let it explore:

> explora este proyecto y propón un roadmap para el próximo trimestre

It reads the project without changing it, lists candidates with evidence, scores them, and records what it cut and why.

Files go to `roadmap/` in your project unless you name another folder. To update, say what happened ("accounts took two weeks longer"); it edits the same file and renders the next version.

## What the report shows

- The recommendation and the decisions it needs from you.
- A Gantt chart with milestones and the critical path.
- What can start first and what each step unlocks, and a prerequisite diagram.
- Milestones with their dates, late ones flagged.
- Items ranked by priority, with why, done when and slack.
- What was left out, and the assumptions.
- From the second version on, what was added, changed or removed.

The script can also be run by hand:

```bash
python3 scripts/roadmap.py check roadmap/roadmap.json    # validate and print the schedule
python3 scripts/roadmap.py render roadmap/roadmap.json   # write v1.html, v2.html, ...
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

MIT. See [LICENSE](LICENSE).
