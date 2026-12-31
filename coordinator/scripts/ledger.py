#!/usr/bin/env python3
"""The only writer of the coordinator's markdown ledger (tasks, gaps, decisions, log)."""

import argparse
import json
import shlex
import sys
from pathlib import Path
from urllib.parse import quote

from ledger_rules import (IMPACTS, LENSES, REWORK, SETTABLE, SEVERITIES, STATUSES, YES_NO,
    check_lowering, check_module_reviewer, check_move, check_review, checked, fill_settings,
    known_model, manager_note, model_rows,
    model_table, module_waits, modules_to_review,
    read_votes, reviewed, second_review, settings, tally, task_changes, tier_for, top_choice)
from ledger_store import (DEFAULT_FOLDER, KINDS, LedgerError, add_review, all_items, append_log, append_section, create,
    config_file, kind_of, load, locked, new_body, now, one_line, optimize_setting, project_name,
    quote_headings, read_config, resolve_root, save, save_config, section_text, set_section,
    write_atomic, write_config)

MAX_COUNCILS = 3
CONTEXT_LIMIT = 2000  # characters, about 500 tokens: a longer context means the task is too big
PROJECT_TEMPLATE = """---
project: {project}
autonomy: 2
council_min_agree: 4
council_min_margin: 1.0
council_voters: 5
max_sweep_rounds: 5
max_review_rounds: 2
max_fix_attempts: 3
max_agent_steps: 30
max_agent_minutes: 15
max_coordinator_steps: 80
max_parallel_modules: 4
second_review: module
---

## Preferences

## Workflows

## Verify commands

## Council perspectives

## Notes
"""
TEMPLATES = {
    "MODELS.md": "# Models\n\nRun `models.py detect` to fill this file.\n",
    "ARCHITECTURE.md": "# Architecture record\n\nDated entries, newest last. "
                       "Never edit an old entry; add a new one.\n",
    "LEDGER.md": "# Ledger\n",
}


WORKER_RULES = """- Read and change only what the context names. Do not open the rest of the ledger.
- Do not start other agents. Never push.
- Put related commands in one call, and print only the lines you need.
- Stop at {steps} tool calls or {minutes} minutes: commit what works and reply TOO_BIG.
- Commit before you reply, on your task branch or on the branch the context names.
- Write and delete only inside your worktree, temporary files included.

## Reply

First line: DONE, DONE_WITH_CONCERNS, NEEDS_CONTEXT, BLOCKED or TOO_BIG.
Then at most 15 lines: what changed, the commit range, each command you ran with the line that
proves its result, concerns, and anything wrong you noticed outside this task.
For TOO_BIG: what is finished and what is left. Say "not verified" for what you did not check."""
REVIEWER_RULES = """- You did not write this. Check it; do not fix it.
- Run the commands yourself. The worker's evidence is a claim, not proof.
- Do not open the rest of the ledger, and do not start other agents.
- Write and delete only inside your worktree, temporary files included.
- Put related commands in one call, and print only the lines you need.
- A real defect outside this review: name it in one line, after the verdict.
- Stop at {steps} tool calls or {minutes} minutes and mark the rest "not verified".

## Reply

First line: PASS or CHANGES. PASS needs {passing}.
PASS: one more line with the commands you ran. CHANGES: one line per {failure},
with the proof. No praise, no summary."""
MODULE_RULES = """- Each task was already reviewed alone. Do not check its criteria again.
- Look only for what one task's review cannot see: pieces that do not fit together, contradictions,
  duplicated logic, a path nobody handles, a security hole between two pieces.
"""
COORDINATOR_RULES = """- You coordinate this module only, with everything SKILL.md gives a coordinator: scouts, workers,
  reviewers, councils, gap fixes. Read references/modules.md, "You coordinate one module", first.
- The plan is approved. Your manager is the main coordinator: what you cannot
  settle goes in your reply, never to the user.
- Change only what the context gives this module. Do not start another module coordinator.
- Check your state with: ledger.py --root {root} status --module {name}
- At {steps} tool calls, or when your conversation gets long: let running agents finish, bring the
  ledger up to date and reply CONTINUE.

## Reply

First line: DONE, CONTINUE, NEEDS_DECISION or BLOCKED.
Then at most 15 lines: the module branch and its last commit, the verify command with the line that
proves it, every gap still open with its id and flag (needs you, blocked), rulings that affect other
modules, lessons for PROJECT.md or MODELS.md. Say "not verified" for what you did not check."""


class Parser(argparse.ArgumentParser):
    """Keeps usage errors to the same one-line, exit-2 shape as every other refusal."""

    def error(self, message):
        """Raise instead of printing multi-line usage."""
        raise LedgerError(message)


def cmd_config(root, args):
    """Show where ledgers go, after changing it when --destination is given."""
    if args.destination:
        write_config(args.destination, args.path)
    if args.optimize:
        save_config({**read_config(), "optimize": args.optimize == "on"})
    data = read_config()
    print(f"destination: {data.get('destination', 'repo')}")
    print(f"path: {data.get('path', '(inside each repository)')}")
    print(f"ledger for this project: {resolve_root(args)}")
    print(f"optimize: {optimize_setting()}")
    print(f"settings file: {config_file()}")


def cmd_init(root, args):
    """Create the ledger layout without touching anything that already exists."""
    for folder in (*KINDS, "reports"):
        (root / folder).mkdir(parents=True, exist_ok=True)
    files = {"PROJECT.md": PROJECT_TEMPLATE.format(project=project_name(args)), **TEMPLATES}
    created = [name for name in files if not (root / name).exists()]
    for name in created:
        write_atomic(root / name, files[name])
    if created:
        append_log(root, f"init: created {', '.join(created)}")
    print(root)
    if created and root.name == DEFAULT_FOLDER:
        print(f"note: the ledger is inside the repository; add {DEFAULT_FOLDER}/ to .gitignore "
              "unless you mean to commit it", file=sys.stderr)


def short_context(text):
    """The only background an agent gets, refused when it is too long to be one small task."""
    text = quote_headings(text)
    if len(text) > CONTEXT_LIMIT:
        raise LedgerError(f"context has {len(text)} characters, limit {CONTEXT_LIMIT}; "
                          "point at files instead of copying them, or split the task")
    return text


def cmd_add_task(root, args):
    """Record a new unit of work."""
    blocked_by = [b.strip() for value in args.blocked_by for b in value.split(",") if b.strip()]
    for blocker in blocked_by:
        load(root, blocker, "tasks")
    if not args.criteria or not all(c.strip() for c in args.criteria):
        raise LedgerError("a task needs at least one non-empty --criteria")
    size = checked("size", args.size)
    model = known_model(model_table(root), one_line(args.model))
    fields = {
        "status": "todo", "priority": checked("priority", args.priority),
        "impact": args.impact, "size": size, "tier": tier_for(size),
        "module": checked("module", args.module), "critical": args.critical,
        "model": model, "reviewer": one_line(args.reviewer), "rounds": 0,
        "blocked_by": blocked_by, "raised_gaps": [], "review_passed": "no",
        "past_models": [model] if model else [], "passes": [], "rounds_on_model": 0,
        "needs_evidence": "yes", "manager_approved": "no",
    }
    criteria = "\n".join(f"- [ ] {one_line(c)}" for c in args.criteria)
    body = new_body(Context=short_context(args.context), Acceptance_criteria=criteria, Evidence="", Review_notes="")
    print(create(root, "tasks", args.title, fields, body))


def cmd_add_gap(root, args):
    """Record a gap and link it back to the task that raised it."""
    raised_by = one_line(args.raised_by)
    task = load(root, raised_by, "tasks") if raised_by.startswith("T-") else None
    fields = {"status": "open", "lens": args.lens, "severity": args.severity,
              "raised_by": raised_by, "round": checked("round", args.round), "fix_task": "",
              "module": one_line(args.module) or (task[1].get("module", "") if task else "")}
    body = new_body(Detail=quote_headings(args.detail), Evidence="")
    gap_id = create(root, "gaps", args.title, fields, body)
    if task:
        path, meta, task_body = task
        meta = {**meta, "raised_gaps": [*meta.get("raised_gaps", []), gap_id]}
        save(root, path, meta, task_body, f"{raised_by} raised {gap_id}")
    print(gap_id)


def cmd_add_decision(root, args):
    """Record an open question with its candidate answers."""
    options = [one_line(o) for o in args.option]
    if len(options) < 2 or len(set(options)) != len(options) or not all(options):
        raise LedgerError("a decision needs at least 2 distinct, non-empty options")
    fields = {"status": "open", "options": options, "reversible": args.reversible,
              "councils": 0, "verdict": "", "decided_by": "", "ambiguous": "no"}
    body = new_body(Context=quote_headings(args.context), Council_rounds="", Ruling="")
    print(create(root, "decisions", args.title, fields, body))


def cmd_set(root, args):
    """Edit plain fields; status, verdict and review state only change through their commands."""
    path, meta, body = load(root, args.id)
    quote = manager_note(args)
    kind = kind_of(args.id)
    allowed = SETTABLE[kind]
    changes = {}
    for pair in args.pairs:
        key, sep, value = pair.partition("=")
        if not sep or key not in allowed:
            raise LedgerError(f"cannot set {pair!r}; settable: {', '.join(allowed)}")
        changes[key] = checked(key, value)
    note = ", ".join(f"{k}={v}" for k, v in changes.items())
    if "fix_task" in changes:
        load(root, changes["fix_task"], "tasks")
        # a gap linked before fix_tasks existed has one attempt already
        tried = meta.get("fix_tasks") or [t for t in [meta.get("fix_task")] if t]
        if changes["fix_task"] not in tried:
            limit = settings(root)["max_fix_attempts"]
            if len(tried) >= limit:
                raise LedgerError(f"{args.id} reached max_fix_attempts ({limit}): stop trying, keep it "
                                  "open and report it with the flag 'needs you'")
            tried = [*tried, changes["fix_task"]]
        changes["fix_tasks"] = tried
    if "reversible" in changes and meta["status"] == "ambiguous":
        raise LedgerError("reversible cannot change while the decision is ambiguous")
    if kind == "tasks":
        check_lowering(meta, changes, args.by)
        changes = task_changes(root, meta, changes)
    if args.note and quote is None:
        note = f"{note} ({args.note})"
    save(root, path, {**meta, **changes}, body, f"{args.id} set {note} by {args.by}", quote)


def cmd_context(root, args):
    """Replace the context section of a task."""
    path, meta, body = load(root, args.id, "tasks")
    text = short_context(args.text)
    if not text:
        raise LedgerError("context must not be empty")
    save(root, path, meta, set_section(body, "Context", text), f"{args.id} context set")


def cmd_brief(root, args):
    """Print the one page an agent works from: its own section of the ledger and nothing else."""
    _, meta, body = load(root, args.id, "tasks")
    context = section_text(body, "Context")
    if not context:
        raise LedgerError(f"{args.id} has no context; add it with: context {args.id} \"...\"")
    parts = [("Context", context), ("Acceptance criteria", section_text(body, "Acceptance criteria"))]
    last_round = section_text(body, "Review notes").rpartition("### Round ")[2]
    if args.reader == "reviewer":
        parts.append(("Worker's evidence", section_text(body, "Evidence")))
    if last_round and " — changes\n" in last_round:
        title = "Findings to fix" if args.reader == "worker" else "Findings of the last review"
        parts.append((title, last_round.partition("\n")[2].strip()))
    limits = settings(root)
    rules = WORKER_RULES if args.reader == "worker" else REVIEWER_RULES
    parts.append(("Rules", rules.format(steps=limits["max_agent_steps"],
                                        minutes=limits["max_agent_minutes"],
                                        passing="every criterion met and verified",
                                        failure="failed criterion")))
    print(f"# {args.id} {meta['title']}\n")
    print("\n\n".join(f"## {name}\n\n{text}" for name, text in parts if text))


def cmd_evidence(root, args):
    """Attach proof; done and closed depend on it."""
    path, meta, body = load(root, args.id)
    if (args.text is None) == (args.file is None):
        raise LedgerError("give either TEXT or --file")
    text = args.text if args.file is None else Path(args.file).read_text(encoding="utf-8")
    if not text.strip():
        raise LedgerError("evidence must not be empty")
    block = f"- {now()} " + "\n  ".join(quote_headings(text).split("\n"))
    if "needs_evidence" in meta:
        meta = {**meta, "needs_evidence": "no"}
    save(root, path, meta, append_section(body, "Evidence", block), f"{args.id} evidence added")


def cmd_review(root, args):
    """Record an independent verdict on a task."""
    path, meta, body = load(root, args.id, "tasks")
    reviewer = one_line(args.by)
    if not reviewer or not args.notes.strip():
        raise LedgerError("--by and --notes must not be empty")
    table = model_table(root)
    check_review(table, meta, reviewer, args.verdict)
    limit = settings(root)["max_review_rounds"]
    changed = reviewed(table, meta, reviewer, args.verdict, second_review(root))
    entry = (f"### Round {meta.get('rounds', 0) + 1} — {reviewer} — {args.verdict}\n\n{now()}\n\n"
             f"{quote_headings(args.notes)}\n")
    save(root, path, changed, append_section(body, "Review notes", entry),
         f"{args.id} {meta['status']} -> {changed['status']} "
         f"(review {args.verdict} by {reviewer})")
    again = meta.get("rounds") or reviewer.lower() in map(str.lower, meta.get("passes", []))
    kind = "repeat" if again else "second" if meta.get("passes") else "first"
    add_review(root, kind=kind, tasks=[args.id], by=reviewer, verdict=args.verdict)
    failed = changed.get("rounds_on_model", 0)
    if args.verdict == "changes" and failed >= limit:
        print(f"ESCALATE: {args.id} failed {failed} rounds on {meta['model']}; "
              "give it to a fresh worker one tier up")


def module_file(root, module):
    """Where the context of a module's coordinator is kept; quoting keeps any name a valid file."""
    return root / "modules" / f"{quote(module, safe=' ')}.md"


def cmd_module_context(root, args):
    """Replace what the coordinator of a module knows before it starts."""
    text = short_context(args.text)
    if not text:
        raise LedgerError("context must not be empty")
    if not any(t.get("module") == args.module for t in all_items(root, "tasks")):
        raise LedgerError(f"no task has module {args.module!r}")
    path = module_file(root, args.module)
    path.parent.mkdir(exist_ok=True)
    write_atomic(path, text + "\n")
    append_log(root, f"module {args.module} context set")


def coordinator_page(root, module):
    """The page a module's coordinator starts from, also after another one handed over."""
    path = module_file(root, module)
    if not path.is_file():
        raise LedgerError(f"module {module!r} has no context; add it with: module-context")
    if waits := module_waits(root, module):
        raise LedgerError(f"module {module!r} builds on unfinished modules: {', '.join(waits)}")
    tasks = [t for t in all_items(root, "tasks") if t.get("module") == module]
    lines = [f"- {t['id']} {t['status']} {t['title']}"
             + (f" (after {', '.join(t['blocked_by'])})" if t["blocked_by"] else "") for t in tasks]
    gaps = [f"- {g['id']} {g['severity']} {g['title']}" for g in all_items(root, "gaps")
            if g["status"] in ("open", "fixing") and gap_module(g, tasks) == module]
    rules = COORDINATOR_RULES.format(root=shlex.quote(str(root)), name=shlex.quote(module),
                                     steps=settings(root)["max_coordinator_steps"])
    parts = [("Context", path.read_text(encoding="utf-8").strip()), ("Tasks", "\n".join(lines)),
             ("Open gaps", "\n".join(gaps)), ("Rules", rules)]
    return f"# Coordinate module {module}\n\n" + "\n\n".join(
        f"## {name}\n\n{text}" for name, text in parts if text)


def gap_module(gap, tasks):
    """The module a gap belongs to; one logged before gaps had a module takes its task's."""
    return gap.get("module") or next(
        (t.get("module", "") for t in tasks if t["id"] == gap.get("raised_by")), "")


def cmd_module_brief(root, args):
    """Print the page of a module's coordinator, or of the one second review when it is finished."""
    if args.reader == "coordinator":
        print(coordinator_page(root, args.module))
        return
    tasks = module_tasks(root, args.module)
    limits = settings(root)
    print(f"# Second review of module {args.module}\n\n## Tasks in it\n")
    for item_id in tasks:
        print(f"- {item_id} {load(root, item_id, 'tasks')[1]['title']}")
    rules = REVIEWER_RULES.format(
        steps=limits["max_agent_steps"], minutes=limits["max_agent_minutes"],
        passing="no problem of that kind", failure="problem")
    print(f"\n## Rules\n\n{MODULE_RULES}{rules}")


def module_tasks(root, module):
    """Tasks the second review of this module covers, refused when it is not due."""
    ready = modules_to_review(root)
    if module not in ready:
        raise LedgerError(f"module {module!r} has no second review due; due: "
                          f"{', '.join(ready) or 'none'}")
    return ready[module]


def cmd_module_review(root, args):
    """Record the second review of a module; its problems become gaps, not reopened tasks."""
    tasks, reviewer = module_tasks(root, args.module), one_line(args.by)
    if not reviewer or not args.notes.strip():
        raise LedgerError("--by and --notes must not be empty")
    check_module_reviewer(root, tasks, reviewer)
    add_review(root, kind="module", module=args.module, tasks=tasks, by=reviewer,
               verdict=args.verdict)
    append_log(root, f"module {args.module} second review {args.verdict} by {reviewer} "
                     f"({', '.join(tasks)}): {args.notes}")
    if args.verdict == "changes":
        print("log each problem with: add gap --raised-by <task>")


def cmd_approve(root, args):
    """The manager's go-ahead for a task too big to start on the coordinator's word."""
    path, meta, body = load(root, args.id, "tasks")
    if not args.note.strip():
        raise LedgerError("--note must not be empty")
    save(root, path, {**meta, "manager_approved": "yes"}, body,
         f"{args.id} manager approved", args.note)


def cmd_criteria(root, args):
    """Add an acceptance criterion; earlier passes did not judge it, so they lapse."""
    path, meta, body = load(root, args.id, "tasks")
    text = one_line(args.text)
    if not text or meta["status"] == "done":
        raise LedgerError("criteria needs non-empty text and a task that is not done")
    changed = {**meta, "passes": [], "review_passed": "no"}
    save(root, path, changed, append_section(body, "Acceptance criteria", f"- [ ] {text}"),
         f"{args.id} criterion added: {text}")


def cmd_move(root, args):
    """Change status when the rules for the target status hold."""
    path, meta, body = load(root, args.id)
    allowed = STATUSES[kind_of(args.id)]
    if args.status not in allowed:
        raise LedgerError(f"status must be one of: {', '.join(allowed)}")
    quote = manager_note(args)
    check_move(root, meta, body, args)
    changed = {**meta, "status": args.status}
    if args.status in REWORK and "review_passed" in meta:
        changed = {**changed, "review_passed": "no", "passes": [], "needs_evidence": "yes"}
    note = " ".join(filter(None, [None if quote else args.note, f"by {args.by}" if args.by else ""]))
    event = f"{args.id} {meta['status']} -> {args.status}" + (f" ({note})" if note else "")
    save(root, path, changed, body, event, quote)


def cmd_rule(root, args):
    """Settle a decision by direct ruling."""
    path, meta, body = load(root, args.id, "decisions")
    if args.choice not in meta["options"]:
        raise LedgerError(f"choice must be one of: {', '.join(meta['options'])}")
    if not args.cost_if_wrong.strip():
        raise LedgerError("--cost-if-wrong must not be empty")
    quote = manager_note(args)
    ambiguous = meta["status"] == "ambiguous"
    if args.by != "manager":
        if meta.get("decided_by") in ("council", "manager"):
            raise LedgerError("only the manager may overrule this verdict: use --by manager")
        if ambiguous and meta["reversible"] == "no":
            raise LedgerError("an ambiguous, irreversible decision needs --by manager")
    entry = (f"- {now()} by {args.by}: **{args.choice}**\n"
             f"  Cost if wrong: {' '.join(args.cost_if_wrong.split())}")
    if args.note:
        entry += f"\n  Note: {' '.join(args.note.split())}"
    changed = {**meta, "status": "decided", "verdict": args.choice, "decided_by": args.by}
    if ambiguous:
        changed["ambiguous"] = "yes"
    save(root, path, changed, append_section(body, "Ruling", entry),
         f"{args.id} {meta['status']} -> decided ({args.choice}, by {args.by})", quote)


def council_report(number, votes, options, outcome):
    """Markdown record of a council round."""
    def cell(value):
        """Keep a value inside its table cell."""
        return " ".join(str(value).split()).replace("|", "\\|")

    rows = [f"### Council {number} — {outcome['result']}", "", now(), "",
            "| voter | model | perspective | top | scores |", "|---|---|---|---|---|"]
    for vote in votes:
        scores = "; ".join(f"{o}: {vote['scores'][o]}" for o in options)
        values = (vote["voter"], vote["model"], vote["perspective"],
                  top_choice(vote["scores"]) or "tie", scores)
        rows.append("| " + " | ".join(cell(v) for v in values) + " |")
    means = "; ".join(f"{o}: {m}" for o, m in outcome["means"].items())
    rows += ["", f"Means: {means}",
             f"Agree: {outcome['agree']}/{outcome['voters']} on {outcome['leading']}",
             f"Margin: {outcome['margin']}", ""]
    return "\n".join(rows)


def cmd_council(root, args):
    """Score a council round and decide, stay open or give up as ambiguous."""
    path, meta, body = load(root, args.id, "decisions")
    if meta["councils"] >= MAX_COUNCILS:
        raise LedgerError(f"{args.id} already had {MAX_COUNCILS} councils")
    if meta["status"] != "open":
        raise LedgerError(f"council needs an open decision; {args.id} is {meta['status']}")
    options = meta["options"]
    limits = settings(root)
    votes = read_votes(args.votes, options, limits["council_voters"])
    outcome = tally(votes, options, limits)
    number = meta["councils"] + 1
    changed = {**meta, "councils": number}
    if outcome["result"] == "clear":
        changed = {**changed, "verdict": outcome["leading"], "status": "decided",
                   "decided_by": "council"}
    elif number >= MAX_COUNCILS:
        changed = {**changed, "status": "ambiguous"}
    report = council_report(number, votes, options, outcome)
    save(root, path, changed, append_section(body, "Council rounds", report),
         f"{args.id} council {number} {outcome['result']}: {meta['status']} -> {changed['status']}")
    print(json.dumps({"id": args.id, "council": number, **outcome, "status": changed["status"]}))


def cmd_log(root, args):
    """Free-form event line."""
    if not args.text.strip():
        raise LedgerError("log text must not be empty")
    append_log(root, args.text)


def cmd_list(root, args):
    """Show items as a table or as JSON."""
    kinds = list(KINDS) if args.what == "all" else [args.what]
    items = [m for k in kinds for m in all_items(root, k)
             if not args.status or m["status"] == args.status]
    if args.module:
        tasks = all_items(root, "tasks")
        items = [m for m in items if args.module == (
            gap_module(m, tasks) if m["kind"] == "gaps" else m.get("module"))]
    if args.json:
        print(json.dumps(items))
        return
    keys = {"tasks": ("priority", "impact", "tier", "model"), "gaps": ("severity", "lens"),
            "decisions": ("reversible", "councils", "verdict")}
    for m in items:
        fields = " ".join(f"{k}={m.get(k, '')}" for k in keys[m["kind"]])
        print(f"{m['id']}  {m['status']:<17}  {fields}  {m['title']}")


def module_progress(tasks, gaps):
    """One short entry per module: tasks done of all, and its open gaps."""
    rows = []
    for name in dict.fromkeys(t.get("module") for t in tasks if t["status"] != "parked" and t.get("module")):
        mine = [t for t in tasks if t.get("module") == name and t["status"] != "parked"]
        count = sum(gap_module(g, tasks) == name for g in gaps)
        rows.append(f"{name} {sum(t['status'] == 'done' for t in mine)}/{len(mine)}"
                    + f" ({count} open gaps)" * bool(count))
    return rows


def summarize(root, module=None):
    """What the coordinator needs to pick its next move, in the whole project or one module."""
    items = {k: all_items(root, k) for k in KINDS}
    done = {m["id"] for m in items["tasks"] if m["status"] == "done"}
    if module:
        items = {"gaps": [g for g in items["gaps"] if gap_module(g, items["tasks"]) == module],
                 "tasks": [t for t in items["tasks"] if t.get("module") == module], "decisions": []}
        if not items["tasks"]:
            raise LedgerError(f"no task has module {module!r}")
    limit = settings(root)["max_fix_attempts"]
    counts = {k: {s: n for s in STATUSES[k] if (n := sum(m["status"] == s for m in v))}
              for k, v in items.items()}
    frontier = sorted((m for m in items["tasks"]
                       if m["status"] == "todo" and set(m.get("blocked_by", [])) <= done),
                      key=lambda m: m["priority"])
    gaps = sorted((m for m in items["gaps"] if m["status"] in ("open", "fixing")),
                  key=lambda m: SEVERITIES.index(m["severity"]))
    return {
        "counts": counts,
        "critical_open": [m["id"] for m in items["gaps"]
                          if m["severity"] == "critical" and m["status"] in ("open", "fixing")],
        "frontier": [m["id"] for m in frontier],
        "open_gaps": [m["id"] for m in gaps],
        "at_fix_limit": [m["id"] for m in gaps
                         if m["status"] == "open" and len(m.get("fix_tasks", [])) >= limit],
        "modules": module_progress(items["tasks"], gaps),
        "manager_actions": sum(
            line.startswith("MANAGER:")
            for line in (root / "LEDGER.md").read_text(encoding="utf-8").split("\n")),
        "ambiguous": [m["id"] for m in items["decisions"] if m["status"] == "ambiguous"],
        "modules_to_review": [m for m in modules_to_review(root) if module in (None, m)],
        "optimize": optimize_setting(),
        "models_enabled": [f"{v}/{m}" for v, m, enabled in model_rows(root) if enabled],
        "models_disabled": [f"{v}/{m}" for v, m, enabled in model_rows(root) if not enabled],
    }


def cmd_status(root, args):
    """Print the summary, after completing the settings of a ledger made by an older version."""
    fill_settings(root)
    summary = summarize(root, args.module)
    if args.json:
        print(json.dumps(summary))
        return
    for kind, by_status in summary.pop("counts").items():
        print(f"{kind}: " + (", ".join(f"{s} {n}" for s, n in by_status.items()) or "none"))
    for name in ("manager_actions", "optimize"):
        print(f"{name}: {summary.pop(name)}")
    for name, ids in summary.items():
        print(f"{name}: {', '.join(ids) or 'none'}")


def add_parsers(sub):
    """Declare `add task|gap|decision`."""
    kinds = sub.add_parser("add").add_subparsers(dest="kind", required=True)
    task = kinds.add_parser("task")
    task.set_defaults(func=cmd_add_task)
    for flag in ("--title", "--priority", "--size"):
        task.add_argument(flag, required=True)
    task.add_argument("--impact", required=True, choices=IMPACTS)
    task.add_argument("--model", default="")
    task.add_argument("--reviewer", default="")
    task.add_argument("--criteria", action="append", default=[])
    task.add_argument("--module", default="general")
    task.add_argument("--critical", choices=YES_NO, default="no")
    task.add_argument("--context", default="")
    task.add_argument("--blocked-by", action="append", default=[])
    gap = kinds.add_parser("gap")
    gap.set_defaults(func=cmd_add_gap)
    gap.add_argument("--title", required=True)
    gap.add_argument("--lens", required=True, choices=LENSES)
    gap.add_argument("--severity", required=True, choices=SEVERITIES)
    gap.add_argument("--raised-by", default="")
    gap.add_argument("--round", default="0")
    gap.add_argument("--detail", default="")
    gap.add_argument("--module", default="", help="default: the module of the task that raised it")
    decision = kinds.add_parser("decision")
    decision.set_defaults(func=cmd_add_decision)
    decision.add_argument("--title", required=True)
    decision.add_argument("--option", action="append", default=[])
    decision.add_argument("--reversible", choices=YES_NO, default="yes")
    decision.add_argument("--context", default="")


def change_parsers(sub):
    """Declare the commands that modify existing items."""
    def command(name, func):
        """A subcommand that starts with an item id."""
        parser = sub.add_parser(name)
        parser.set_defaults(func=func)
        parser.add_argument("id")
        return parser

    edit = command("set", cmd_set)
    edit.add_argument("pairs", nargs="+", metavar="key=value")
    edit.add_argument("--by", choices=("coordinator", "manager"), default="coordinator")
    edit.add_argument("--note")
    command("context", cmd_context).add_argument("text")
    brief = command("brief", cmd_brief)
    brief.add_argument("--for", dest="reader", choices=("worker", "reviewer"), default="worker")
    evidence = command("evidence", cmd_evidence)
    evidence.add_argument("text", nargs="?")
    evidence.add_argument("--file")
    review = command("review", cmd_review)
    review.add_argument("--by", required=True)
    review.add_argument("--verdict", required=True, choices=("pass", "changes"))
    review.add_argument("--notes", required=True)
    page = sub.add_parser("module-brief")
    page.set_defaults(func=cmd_module_brief)
    page.add_argument("module")
    page.add_argument("--for", dest="reader", choices=("coordinator", "reviewer"),
                      default="reviewer")
    about = sub.add_parser("module-context")
    about.set_defaults(func=cmd_module_context)
    about.add_argument("module")
    about.add_argument("text")
    second = sub.add_parser("module-review")
    second.set_defaults(func=cmd_module_review)
    second.add_argument("module")
    second.add_argument("--by", required=True)
    second.add_argument("--verdict", required=True, choices=("pass", "changes"))
    second.add_argument("--notes", required=True)
    move = command("move", cmd_move)
    move.add_argument("status")
    move.add_argument("--note")
    move.add_argument("--by")
    rule = command("rule", cmd_rule)
    rule.add_argument("--choice", required=True)
    rule.add_argument("--cost-if-wrong", required=True)
    rule.add_argument("--by", choices=("coordinator", "manager"), default="coordinator")
    rule.add_argument("--note")
    command("council", cmd_council).add_argument("--votes", required=True)
    command("approve", cmd_approve).add_argument("--note", required=True)
    command("criteria", cmd_criteria).add_argument("text")


def build_parser():
    """The whole command line."""
    parser = Parser(prog="ledger.py")
    parser.add_argument("--root")
    parser.add_argument("--project")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init").set_defaults(func=cmd_init)
    sub.add_parser("path").set_defaults(func=lambda root, args: print(root))
    config = sub.add_parser("config")
    config.set_defaults(func=cmd_config)
    config.add_argument("--destination")
    config.add_argument("--path")
    config.add_argument("--optimize", choices=("on", "off"))
    add_parsers(sub)
    change_parsers(sub)
    log = sub.add_parser("log")
    log.set_defaults(func=cmd_log)
    log.add_argument("text")
    listing = sub.add_parser("list")
    listing.set_defaults(func=cmd_list)
    listing.add_argument("what", nargs="?", default="all", choices=(*KINDS, "all"))
    listing.add_argument("--status")
    listing.add_argument("--module")
    listing.add_argument("--json", action="store_true")
    status = sub.add_parser("status")
    status.set_defaults(func=cmd_status)
    status.add_argument("--json", action="store_true")
    status.add_argument("--module")
    return parser


def main(argv=None):
    """Run one command; every refusal is one stderr line and exit code 2."""
    try:
        args = build_parser().parse_args(argv)
        root = resolve_root(args)
        if args.command in ("init", "path", "config"):
            args.func(root, args)
            return 0
        if not (root / "LEDGER.md").is_file():
            raise LedgerError(f"no ledger at {root}; run init first")
        with locked(root):
            args.func(root, args)
    except (LedgerError, OSError, UnicodeError) as err:
        print(f"error: {' '.join(str(err).split())}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
