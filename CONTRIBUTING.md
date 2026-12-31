# Contributing

Thanks for helping. Bug reports, ideas and small fixes are all welcome, in English or Spanish.

## Where to start

- **Found a bug, or a skill did something odd?** [Open an issue](https://github.com/abrahamjaimeo/skills/issues) with the skill's name, your Claude Code version, what you asked and what happened. Remove private data first: skill output often quotes your project.
- **Want to fix something small?** Open a pull request directly.
- **Want to add a skill or change how one behaves?** Open an issue before you write it, so nobody works for nothing.

## Try your change

Clone the repository, then start Claude Code in any test project with your copy of the skill:

```bash
claude --plugin-dir /path/to/skills/foresight-premortem
```

`--plugin-dir` lasts for that session only. If you already have the skill installed, turn that copy off first, so you know which one answers.

## Before you open a pull request

1. Run the unit tests of the skill you touched. foresight-premortem has none.

   ```bash
   python3 -m unittest discover -s roadmap-planner/scripts -p 'test_*.py'
   ```

   ```bash
   python3 -m unittest discover -s coordinator/scripts -p 'test_*.py'
   ```

   ```bash
   uv run --with "reportlab==4.5.1" --with "pypdf==6.21.4" python -m unittest discover -s cv-polish/scripts -p 'test_*.py'
   ```

2. Check the plugin files:

   ```bash
   claude plugin validate ./foresight-premortem --profile directory
   ```

   For foresight-premortem, the warning about a missing icon is expected: its icon is kept in the directory's portal.

3. If you changed a `SKILL.md`, say in the pull request what you asked Claude and what it did before and after. The eval cases help (in each skill's `evals/`, and in `evals/foresight-premortem/` for foresight-premortem), but they start real agent runs and cost tokens, so running them is optional. To run the foresight-premortem ones, copy that folder into a scratch copy of the plugin as `evals/`.

## Rules

- **One skill, one job.** A skill must not overlap with another one here. If you change a `description`, check the messages in [evals/foresight-premortem/triggers.md](evals/foresight-premortem/triggers.md): the right skill must still start.
- **No real people and no private data**, in examples and tests too. Use placeholders such as John Doe and `example.com`.
- **No new dependencies** without an issue first. The roadmap-planner and coordinator scripts use only the Python standard library.
- **Keep the README true.** If a skill starts to run, write or send something new, add it under "What it runs, writes and sends". Update the diagrams when the flow changes.
- **Keep it short.** Every line of a `SKILL.md` costs tokens on every use.
- **Keep the short versions apart.** The plugins in `directory/` go to Claude's plugin directory: no scripts, no shell commands in any text, and nothing promised that only the complete skill does. They step aside when the complete skill is present.
- One topic per pull request.

## Releases

The maintainer raises `version` in the skill's `.claude-plugin/plugin.json` with each release. People who installed the plugin only get an update when that number changes.

## License

By contributing you agree that your work is published under the [MIT license](LICENSE).
