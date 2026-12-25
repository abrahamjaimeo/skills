#!/usr/bin/env python3
"""The only writer of the coordinator's markdown ledger (tasks, gaps, decisions, log)."""

import argparse
import json
import sys
from pathlib import Path

from ledger_rules import (IMPACTS, LENSES, REWORK, SETTABLE, SEVERITIES, STATUSES, YES_NO,
    check_lowering, check_move, check_review, checked, known_model, manager_note, model_rows,
    model_table,
    read_votes, reviewed, settings, tally, task_changes, tier_for, top_choice)
from ledger_store import (DEFAULT_FOLDER, KINDS, LedgerError, all_items, append_log, append_section, create,
    config_file, kind_of, load, locked, new_body, now, one_line, project_name, quote_headings,
    read_config, resolve_root, save, write_atomic, write_config)

MAX_COUNCILS = 3
PROJECT_TEMPLATE = """---
project: {project}
autonomy: 2
council_min_agree: 4
council_min_margin: 1.0
council_voters: 5
max_sweep_rounds: 5
max_review_rounds: 2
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


class Parser(argparse.ArgumentParser):
    """Keeps usage errors to the same one-line, exit-2 shape as every other refusal."""

    def error(self, message):
        """Raise instead of printing multi-line usage."""
        raise LedgerError(message)


def cmd_config(root, args):
    """Show where ledgers go, after changing it when --destination is given."""
    if args.destination:
        write_config(args.destination, args.path)
    data = read_config()
    print(f"destination: {data.get('destination', 'repo')}")
    print(f"path: {data.get('path', '(inside each repository)')}")
    print(f"ledger for this project: {resolve_root(args)}")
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
        "model": model, "reviewer": one_line(args.reviewer), "rounds": 0,
        "blocked_by": blocked_by, "raised_gaps": [], "review_passed": "no",
        "past_models": [model] if model else [], "passes": [], "rounds_on_model": 0,
        "needs_evidence": "yes", "manager_approved": "no",
    }
    criteria = "\n".join(f"- [ ] {one_line(c)}" for c in args.criteria)
    body = new_body(Acceptance_criteria=criteria, Evidence="", Review_notes="")
    print(create(root, "tasks", args.title, fields, body))


def cmd_add_gap(root, args):
    """Record a gap and link it back to the task that raised it."""
    raised_by = one_line(args.raised_by)
    task = load(root, raised_by, "tasks") if raised_by.startswith("T-") else None
    fields = {"status": "open", "lens": args.lens, "severity": args.severity,
              "raised_by": raised_by, "round": checked("round", args.round), "fix_task": ""}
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
    if "reversible" in changes and meta["status"] == "ambiguous":
        raise LedgerError("reversible cannot change while the decision is ambiguous")
    if kind == "tasks":
        check_lowering(meta, changes, args.by)
        changes = task_changes(root, meta, changes)
    if args.note and quote is None:
        note = f"{note} ({args.note})"
    save(root, path, {**meta, **changes}, body, f"{args.id} set {note} by {args.by}", quote)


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
    changed = reviewed(table, meta, reviewer, args.verdict)
    entry = (f"### Round {meta.get('rounds', 0) + 1} — {reviewer} — {args.verdict}\n\n{now()}\n\n"
             f"{quote_headings(args.notes)}\n")
    save(root, path, changed, append_section(body, "Review notes", entry),
         f"{args.id} {meta['status']} -> {changed['status']} "
         f"(review {args.verdict} by {reviewer})")
    failed = changed.get("rounds_on_model", 0)
    if args.verdict == "changes" and failed >= limit:
        print(f"ESCALATE: {args.id} failed {failed} rounds on {meta['model']}; "
              "give it to a fresh worker one tier up")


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
    if args.json:
        print(json.dumps(items))
        return
    keys = {"tasks": ("priority", "impact", "tier", "model"), "gaps": ("severity", "lens"),
            "decisions": ("reversible", "councils", "verdict")}
    for m in items:
        fields = " ".join(f"{k}={m.get(k, '')}" for k in keys[m["kind"]])
        print(f"{m['id']}  {m['status']:<17}  {fields}  {m['title']}")


def summarize(root):
    """What the coordinator needs to pick its next move."""
    items = {k: all_items(root, k) for k in KINDS}
    counts = {k: {s: n for s in STATUSES[k] if (n := sum(m["status"] == s for m in v))}
              for k, v in items.items()}
    done = {m["id"] for m in items["tasks"] if m["status"] == "done"}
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
        "manager_actions": sum(
            line.startswith("MANAGER:")
            for line in (root / "LEDGER.md").read_text(encoding="utf-8").split("\n")),
        "ambiguous": [m["id"] for m in items["decisions"] if m["status"] == "ambiguous"],
        "models_enabled": [f"{v}/{m}" for v, m, enabled in model_rows(root) if enabled],
        "models_disabled": [f"{v}/{m}" for v, m, enabled in model_rows(root) if not enabled],
    }


def cmd_status(root, args):
    """Print the summary."""
    summary = summarize(root)
    if args.json:
        print(json.dumps(summary))
        return
    for kind, by_status in summary.pop("counts").items():
        print(f"{kind}: " + (", ".join(f"{s} {n}" for s, n in by_status.items()) or "none"))
    print(f"manager_actions: {summary.pop('manager_actions')}")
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
    task.add_argument("--blocked-by", action="append", default=[])
    gap = kinds.add_parser("gap")
    gap.set_defaults(func=cmd_add_gap)
    gap.add_argument("--title", required=True)
    gap.add_argument("--lens", required=True, choices=LENSES)
    gap.add_argument("--severity", required=True, choices=SEVERITIES)
    gap.add_argument("--raised-by", default="")
    gap.add_argument("--round", default="0")
    gap.add_argument("--detail", default="")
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
    evidence = command("evidence", cmd_evidence)
    evidence.add_argument("text", nargs="?")
    evidence.add_argument("--file")
    review = command("review", cmd_review)
    review.add_argument("--by", required=True)
    review.add_argument("--verdict", required=True, choices=("pass", "changes"))
    review.add_argument("--notes", required=True)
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
    add_parsers(sub)
    change_parsers(sub)
    log = sub.add_parser("log")
    log.set_defaults(func=cmd_log)
    log.add_argument("text")
    listing = sub.add_parser("list")
    listing.set_defaults(func=cmd_list)
    listing.add_argument("what", nargs="?", default="all", choices=(*KINDS, "all"))
    listing.add_argument("--status")
    listing.add_argument("--json", action="store_true")
    status = sub.add_parser("status")
    status.set_defaults(func=cmd_status)
    status.add_argument("--json", action="store_true")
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
