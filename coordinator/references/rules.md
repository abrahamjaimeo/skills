# The manager's rules file

Optional. One file, owned by the manager, that says which projects the coordinator may work on and what always needs a yes. The coordinator reads it and never edits it.

Location: the path in `$COORDINATOR_RULES`, else `~/.coordinator/RULES.md`.

## What the coordinator does with it

- No rules file: `PROJECT.md` in the ledger sets the autonomy.
- Rules file lists this project: read the project file it points to and follow both.
- Rules file exists and does not list this project: act at autonomy 1 (propose only), whatever `PROJECT.md` says, and ask the manager for the project's rules.

A line `Optimization: off` in either file means no improvement proposals there, whatever `ledger.py config` says. The run is still measured.

Permission never carries from one project to another.

## Format

Plain markdown. The coordinator needs a table of projects and a list of actions that always wait for the manager. Paths in the "Rules" column are relative to the rules file.

```markdown
# Rules

## Which projects

| Project | Folder | Rules |
|---|---|---|
| acme-notes | `~/code/acme-notes` (and its worktrees) | `projects/acme-notes.md` |

- Any other folder: no permission. Ask first.

## Always ask first, in every project

- Spending money, or creating accounts or credentials.
- Sending messages to people, or publishing anything others can see.
- Permanently deleting data.
- Weakening a security or permission setting.
```

A project file (`projects/acme-notes.md`) holds what is specific to that project: the working branch, what may run without asking, hard rules such as "never touch production data".

The rules file can only narrow what `SKILL.md` allows. It cannot grant the actions listed under "Autonomy" there as staying with the manager.
