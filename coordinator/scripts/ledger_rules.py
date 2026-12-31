"""The gates: what the ledger accepts and refuses."""

import json
import math
import re
from pathlib import Path

from ledger_store import (LedgerError, NUMBER_KEYS, all_items, append_log, kind_of, load, one_line,
    read_doc, read_reviews, section_text, write_atomic)

STATUSES = {
    "tasks": ("todo", "doing", "in-review", "changes-requested", "done", "parked"),
    "gaps": ("open", "fixing", "closed", "deferred"),
    "decisions": ("open", "decided", "ambiguous"),
}
IMPACTS = ("high", "medium", "low")
SEVERITIES = ("critical", "high", "medium", "low")
LENSES = ("testing", "security", "observability", "performance", "harness", "docs", "ux", "infra")
YES_NO = ("yes", "no")
ENUMS = {"impact": IMPACTS, "severity": SEVERITIES, "lens": LENSES, "reversible": YES_NO,
         "critical": YES_NO}
SETTABLE = {
    "tasks": ("title", "priority", "impact", "size", "model", "reviewer", "module",
              "critical"),
    "gaps": ("title", "lens", "severity", "raised_by", "round", "fix_task", "module"),
    "decisions": ("title", "reversible"),
}
SETTINGS = {"council_min_agree": 4, "council_min_margin": 1.0, "council_voters": 5,
            "max_review_rounds": 2, "max_agent_steps": 30, "max_agent_minutes": 15,
            "max_fix_attempts": 3, "max_coordinator_steps": 80, "max_parallel_modules": 4}
MIN_VOTERS = 3
# module: one second review per finished module. task: a second review on every top-tier task.
# off: no second review. A critical task always gets its own.
SECOND_REVIEW = ("module", "task", "off")
APPROVAL_SIZE = 86
TIERS = ("small", "mid", "top", "top+manager")
TWO_PASS_TIERS = ("top", "top+manager")
REWORK = ("todo", "doing", "changes-requested")


def tier_for(size):
    """Size decides which model tier takes a task."""
    if size <= 20:
        return "small"
    if size <= 55:
        return "mid"
    return "top" if size <= 85 else "top+manager"


def checked(key, value):
    """Validate a user-supplied field and give it its stored type."""
    text = one_line(value)
    if key in ENUMS and text not in ENUMS[key]:
        raise LedgerError(f"{key} must be one of: {', '.join(ENUMS[key])}")
    if key not in NUMBER_KEYS:
        if key in ("title", "module") and not text:
            raise LedgerError(f"{key} must not be empty")
        return text
    low, high = {"size": (0, 100), "priority": (1, None), "round": (0, None)}[key]
    if not re.fullmatch(r"\d+", text) or int(text) < low or (high and int(text) > high):
        raise LedgerError(f"{key} must be an integer >= {low}" + (f" and <= {high}" if high else ""))
    return int(text)


def manager_note(args):
    """The quote that makes a claimed manager action auditable; None for anyone else."""
    if args.by != "manager":
        return None
    if not (args.note or "").strip():
        raise LedgerError("--by manager requires --note quoting what the manager said")
    return args.note


def settings(root):
    """Limits as tuned in PROJECT.md."""
    meta = read_doc(root / "PROJECT.md")[0]
    values = {k: meta.get(k, default) for k, default in SETTINGS.items()}
    if not all(isinstance(v, (int, float)) for v in values.values()):
        raise LedgerError(f"{', '.join(SETTINGS)} in PROJECT.md must be numbers")
    if not isinstance(values["council_voters"], int) or values["council_voters"] < MIN_VOTERS:
        raise LedgerError(f"council_voters must be an integer >= {MIN_VOTERS}")
    if not isinstance(values["max_fix_attempts"], int) or values["max_fix_attempts"] < 1:
        raise LedgerError("max_fix_attempts must be an integer >= 1")
    return values


def second_review(root):
    """When work gets a second review, as chosen in PROJECT.md."""
    mode = read_doc(root / "PROJECT.md")[0].get("second_review", SECOND_REVIEW[0])
    if mode not in SECOND_REVIEW:
        raise LedgerError(f"second_review in PROJECT.md must be one of: {', '.join(SECOND_REVIEW)}")
    return mode


def fill_settings(root):
    """Write the default of every setting an older PROJECT.md lacks, so the user can see it."""
    path = root / "PROJECT.md"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    head, sep, body = text.partition("\n---\n")
    if not text.startswith("---\n") or not sep:
        return
    present = read_doc(path)[0]
    missing = {k: v for k, v in {**SETTINGS, "second_review": SECOND_REVIEW[0]}.items()
               if k not in present}
    if missing:
        lines = "".join(f"\n{k}: {v}" for k, v in missing.items())
        write_atomic(path, head + lines + sep + body)
        append_log(root, f"PROJECT.md: added defaults for {', '.join(missing)}")


def modules_to_review(root):
    """Finished modules with two or more built tasks that no second review has covered."""
    if second_review(root) != "module":
        return {}
    covered = {i for r in read_reviews(root) if r["kind"] == "module" for i in r["tasks"]}
    # fix_task covers gaps linked before fix_tasks existed
    fixes = {t for g in all_items(root, "gaps") for t in [*g.get("fix_tasks", []), g.get("fix_task")]}
    modules = {}
    for task in all_items(root, "tasks"):
        if task.get("module") and task["status"] != "parked":
            modules.setdefault(task["module"], []).append(task)
    ready = {}
    for name, tasks in modules.items():
        # Gap fixes and critical tasks had their own review; counting them would never end.
        pending = [t["id"] for t in tasks if t["id"] not in covered | fixes
                   and t.get("critical") != "yes"]
        if len(pending) > 1 and all(t["status"] == "done" for t in tasks):
            ready[name] = pending
    return ready


def module_waits(root, module):
    """Unfinished modules that this one builds on, so its coordinator cannot start yet."""
    tasks = [t for t in all_items(root, "tasks") if t["status"] != "parked"]
    blockers = {b for t in tasks if t.get("module") == module for b in t.get("blocked_by", [])}
    needed = {t.get("module") for t in all_items(root, "tasks") if t["id"] in blockers} - {module}
    unfinished = {t.get("module") for t in tasks if t["status"] != "done"} | set(modules_to_review(root))
    return sorted(needed & unfinished)


def check_module_reviewer(root, ids, reviewer):
    """The second look comes from a model that built none of it, when the project has one."""
    table = model_table(root)
    known_model(table, reviewer)
    workers = [w for i in ids for m in [load(root, i, "tasks")[1]]
               for w in [*m.get("past_models", []), m["model"]] if w]
    free = [f"{v}/{m}" for v, m in table if not any(same_model([(v, m)], f"{v}/{m}", w)
                                                    or w.lower() in (v, m) for w in workers)]
    if any(same_model(table, reviewer, w) for w in workers) and (free or not table):
        raise LedgerError(f"{reviewer} built part of this module; use "
                          f"{', '.join(free) or 'another model'}")


def review_stats(root):
    """How often work passes at first, and whether second reviews find anything."""
    rows = read_reviews(root)
    counts = {}
    for kind in ("first", "second", "module"):
        verdicts = [r["verdict"] for r in rows if r["kind"] == kind]
        counts[kind] = {"total": len(verdicts), "changes": verdicts.count("changes")}
    return counts


def model_table(root):
    """(vendor, model) pairs the coordinator may use; empty until there is a registry."""
    # shortcut: a registry with every row disabled reads as no registry, upgrade if that is hit
    return [(vendor, model) for vendor, model, enabled in model_rows(root) if enabled]


def model_rows(root):
    """(vendor, model, enabled) from MODELS.md; a row is enabled unless Enabled says no."""
    path = root / "MODELS.md"
    header, pairs = None, []
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        if not line.lstrip().startswith("|"):
            header = None
            continue
        cells = [c.strip().lower() for c in line.strip().strip("|").split("|")]
        if header is None:
            header = cells
        elif "vendor" in header and "model" in header and not all(set(c) <= set("-:") for c in cells):
            row = dict(zip(header, cells))
            if row.get("vendor") and row.get("model"):
                pairs.append((row["vendor"], row["model"], row.get("enabled") != "no"))
    return pairs


def identities(table, name):
    """Registry rows a name may refer to, so aliases cannot disguise one model as two."""
    name = name.lower()
    return {(v, m) for v, m in table if name in (v, m, f"{v}/{m}")}


def same_model(table, first, second):
    """Whether two names can mean the same model."""
    return first.lower() == second.lower() or bool(
        identities(table, first) & identities(table, second))


def known_model(table, name):
    """Refuse a model name the registry does not list."""
    if name and table and not identities(table, name):
        allowed = ", ".join(f"{v}/{m}" for v, m in table)
        raise LedgerError(f"{name!r} is not an enabled model in MODELS.md; allowed: {allowed}")
    return name


def passes_needed(meta, mode):
    """One reviewer per task; two when it is critical, needs the manager, or the project asks."""
    two = (meta.get("critical") == "yes" or meta["tier"] == TIERS[-1]
           or (mode == "task" and meta["tier"] in TWO_PASS_TIERS))
    return 2 if two else 1


def passed_flag(meta, mode):
    """Derive review_passed from the recorded passes and how many this task needs."""
    return "yes" if len(meta.get("passes", [])) >= passes_needed(meta, mode) else "no"


def unfinished_blockers(root, meta):
    """Blockers that are not done yet."""
    return [b for b in meta.get("blocked_by", []) if load(root, b, "tasks")[1]["status"] != "done"]


def check_task_move(root, meta, body, args):
    """Refuse a task status change whose precondition is not met."""
    status, mode = args.status, second_review(root)
    if status == "done" and not (section_text(body, "Evidence") and passed_flag(meta, mode) == "yes"
                                 and meta.get("review_passed") == "yes"):
        raise LedgerError("done requires evidence and a passed review "
                          f"({passes_needed(meta, mode)} reviewer(s) needed)")
    if status in ("doing", "done"):
        if blockers := unfinished_blockers(root, meta):
            raise LedgerError(f"blocked by unfinished: {', '.join(blockers)}")
        if meta["size"] >= APPROVAL_SIZE and meta.get("manager_approved") != "yes":
            raise LedgerError(f"size {meta['size']} needs manager approval: use approve")
    if status == "parked" and not (args.note or "").strip():
        raise LedgerError("parked requires --note")


def check_move(root, meta, body, args):
    """Refuse a status change whose precondition is not met."""
    kind, status = kind_of(args.id), args.status
    if kind == "tasks":
        check_task_move(root, meta, body, args)
    if status == "fixing" and not meta.get("fix_task"):
        raise LedgerError(f"fixing requires a linked task: set {args.id} fix_task=T-...")
    if status == "closed" and not section_text(body, "Evidence"):
        raise LedgerError("closed requires evidence")
    if status == "deferred" and not (args.by == "manager" and (args.note or "").strip()):
        raise LedgerError("only the manager may defer a gap: use --by manager and --note")
    if status == "decided" and not meta.get("verdict"):
        raise LedgerError("decided requires a verdict (use council or rule)")
    settled = meta["status"] == "ambiguous" or meta.get("decided_by") in ("council", "manager")
    if kind == "decisions" and settled and args.by != "manager":
        raise LedgerError("only the manager may reopen this decision: use --by manager")


def check_lowering(meta, changes, by):
    """Shrinking a high-tier task drops its safeguards, so only the manager may do it."""
    if changes.get("critical") == "no" and meta.get("critical") == "yes" and by != "manager":
        raise LedgerError("a critical task stays critical unless --by manager and --note")
    if "size" not in changes or meta["tier"] not in TWO_PASS_TIERS or by == "manager":
        return
    if TIERS.index(tier_for(changes["size"])) < TIERS.index(meta["tier"]):
        raise LedgerError(f"lowering a {meta['tier']} task needs --by manager and --note")


def task_changes(root, meta, changes):
    """Keep derived and safety fields consistent when a task's size or model changes."""
    if "size" in changes:
        changes = {**changes, "tier": tier_for(changes["size"])}
        if changes["size"] != meta["size"]:
            changes["manager_approved"] = "no"
    if "size" in changes or "critical" in changes:
        changes = {**changes, "review_passed": passed_flag({**meta, **changes}, second_review(root))}
    model = changes.get("model")
    if model is None or model.lower() == meta["model"].lower():
        return changes
    table = model_table(root)
    known_model(table, model)
    if model and any(same_model(table, model, p) for p in meta.get("passes", [])):
        raise LedgerError("model cannot become a reviewer that passed this task")
    past = meta.get("past_models", [])
    added = [m for m in (meta["model"], model) if m and m not in past]
    return {**changes, "past_models": [*past, *dict.fromkeys(added)], "rounds_on_model": 0}


def check_review(table, meta, reviewer, verdict):
    """A review counts only if it is independent and has something fresh to judge."""
    if not meta.get("model"):
        raise LedgerError("task has no model; set model= before review")
    if meta["status"] != "in-review":
        raise LedgerError(f"review needs status in-review, not {meta['status']}")
    known_model(table, reviewer)
    workers = [*meta.get("past_models", []), meta["model"]]
    if any(same_model(table, reviewer, w) for w in workers):
        raise LedgerError(f"{reviewer} did this task and may not review it")
    if verdict == "pass" and meta.get("needs_evidence") == "yes":
        raise LedgerError("add fresh evidence before a pass")


def reviewed(table, meta, reviewer, verdict, mode):
    """New frontmatter after a verdict."""
    changed = {**meta, "reviewer": reviewer}
    if verdict == "changes":
        return {**changed, "status": "changes-requested", "rounds": meta.get("rounds", 0) + 1,
                "rounds_on_model": meta.get("rounds_on_model", 0) + 1, "passes": [],
                "review_passed": "no", "needs_evidence": "yes"}
    passes = meta.get("passes", [])
    if not any(same_model(table, reviewer, p) for p in passes):
        passes = [*passes, reviewer]
    changed["passes"] = passes
    return {**changed, "review_passed": passed_flag(changed, mode)}


def valid_vote(vote, options):
    """A vote counts only if it names its voter and scores exactly the options."""
    if not isinstance(vote, dict) or not all(
            isinstance(vote.get(k), str) and vote[k] for k in ("voter", "model", "perspective")):
        return False
    scores = vote.get("scores")
    return (isinstance(scores, dict) and set(scores) == set(options)
            and all(type(s) in (int, float) and 1 <= s <= 10 for s in scores.values()))


def read_votes(file, options, size):
    """Load and validate a council's votes file."""
    try:
        votes = json.loads(Path(file).read_text(encoding="utf-8"))
    except ValueError as err:
        raise LedgerError(f"invalid votes JSON: {err}") from err
    if not isinstance(votes, list) or not votes:
        raise LedgerError("votes must be a non-empty JSON list")
    for index, vote in enumerate(votes, 1):
        if not valid_vote(vote, options):
            raise LedgerError(f"vote {index} needs voter, model, perspective and a 1-10 score "
                              "for every option and no other")
    if len(votes) != size:
        raise LedgerError(f"council needs exactly {size} votes, got {len(votes)}")
    if len({v["voter"] for v in votes}) != len(votes):
        raise LedgerError("each voter may vote only once")
    return votes


def top_choice(scores):
    """A voter's single favourite, or None on a tie."""
    best = max(scores.values())
    winners = [o for o, s in scores.items() if s == best]
    return winners[0] if len(winners) == 1 else None


def tally(votes, options, limits):
    """Apply the agreement and margin rules to one round of votes."""
    tops = [top_choice(v["scores"]) for v in votes]
    means = {o: sum(v["scores"][o] for v in votes) / len(votes) for o in options}
    ranked = sorted(options, key=lambda o: (means[o], tops.count(o)), reverse=True)
    leading, margin = ranked[0], means[ranked[0]] - means[ranked[1]]
    agree = tops.count(leading)
    need = math.ceil(limits["council_min_agree"] * len(votes) / 5 - 1e-9)
    clear = agree >= need and margin >= limits["council_min_margin"] - 1e-9
    return {"result": "clear" if clear else "unclear", "leading": leading, "agree": agree,
            "voters": len(votes), "margin": round(margin, 2),
            "means": {o: round(m, 2) for o, m in means.items()}}
