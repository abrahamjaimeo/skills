#!/usr/bin/env python3
"""Measure what a coordinator run used: tokens, steps and time per agent.

Claude agents are read from this session's Claude Code transcripts, other vendors from runs.jsonl
in the ledger. Only numbers and labels are kept, never what an agent read or wrote.
"""

import argparse
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

from ledger_rules import review_stats, settings
from ledger_store import LedgerError, optimize_setting, resolve_root, write_atomic

# A lean agent type starts near 25k tokens; one that loads every tool can start near 100k.
HEAVY_START = 50_000
TOP = 5
# The Agent tool description that routing.md and modules.md ask for: "module notes: coordinate".
MODULE_LABEL = re.compile(r"module (.+): coordinate")


def read_lines(path):
    """JSON objects of a .jsonl file; a line still being written is skipped."""
    rows = []
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def parse_time(text):
    """An aware datetime from an ISO timestamp; a time without a zone is UTC."""
    try:
        when = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError as err:
        raise LedgerError(f"invalid time: {text!r}") from err
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def agent_row(path, label, since, current):
    """Totals of one transcript, or None when it did nothing in the period."""
    times, usage, calls_tool, model = [], {}, False, ""
    for row in read_lines(path):
        if not isinstance(row.get("timestamp"), str):
            continue
        when = parse_time(row["timestamp"])
        if since and when < since:
            continue
        message = row.get("message")
        if not isinstance(message, dict):
            continue
        times.append(when)  # other lines may carry the time the whole session started
        content = message.get("content")
        blocks = content if isinstance(content, list) else []
        calls_tool = any(isinstance(b, dict) and b.get("type") == "tool_use" for b in blocks)
        if row.get("type") == "assistant" and isinstance(message.get("usage"), dict):
            # One reply is written as several lines with the same id; the last has the totals.
            usage[message.get("id")] = message["usage"]
            if message.get("model") != "<synthetic>":  # a notice of Claude Code itself, not a reply of the model
                model = message.get("model", model)
        elif row.get("type") == "user":
            calls_tool = True  # the agent still owes a reply
    if not usage:
        return None
    contexts = [sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens",
                                           "cache_read_input_tokens")) for u in usage.values()]
    reread = sum(u.get("cache_read_input_tokens") or 0 for u in usage.values())
    output = sum(u.get("output_tokens") or 0 for u in usage.values())
    return {"label": label, "vendor": "claude", "model": model, "steps": len(usage),
            "tokens": sum(contexts) + output, "reread": reread, "output": output,
            "start_context": contexts[0], "peak_context": max(contexts),
            "minutes": round((max(times) - min(times)).total_seconds() / 60, 1),
            "quiet_minutes": round((current - max(times)).total_seconds() / 60, 1),
            "started": min(times).isoformat(), "finished": not calls_tool}


def coordinator_start(session):
    """When the request that first loaded this skill was made; the session may have done other work before. None if unknown."""
    if not re.fullmatch(r"[\w-]+", session):
        return None
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    for path in home.glob(f"*/{session}.jsonl"):
        asked = None
        for row in read_lines(path):
            content = row["message"].get("content") if isinstance(row.get("message"), dict) else None
            blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
            kinds = {b.get("type") for b in blocks}
            if not isinstance(row.get("timestamp"), str):
                continue
            if row.get("type") == "user" and not row.get("isMeta") and "tool_result" not in kinds:
                asked = row["timestamp"]
                text = content if isinstance(content, str) else " ".join(str(b.get("text", "")) for b in blocks)
                if re.search(r"<command-name>/?(?:[\w-]+:)?coordinator</command-name>", text):
                    return parse_time(asked)
            for block in blocks:
                skill = str((block.get("input") or {}).get("skill", "")) if block.get("name") == "Skill" else ""
                if skill.split(":")[-1] == "coordinator":
                    return parse_time(asked or row["timestamp"])
    return None


def claude_rows(session, since, current):
    """The coordinator's own conversation first, then each of its subagents."""
    if not re.fullmatch(r"[\w-]+", session):
        return []
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    rows = []
    for path in home.glob(f"*/{session}.jsonl"):
        rows.append(agent_row(path, "coordinator", since, current))
    for path in sorted(home.glob(f"*/{session}/subagents/agent-*.jsonl")):
        try:
            meta = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        row = agent_row(path, str(meta.get("description") or path.stem), since, current)
        if row:
            row.update(id=path.stem.removeprefix("agent-"), parent=meta.get("parentAgentId", ""))
            row["finished"] = bool(meta.get("finished", row["finished"]))
        rows.append(row)
    return [row for row in rows if row]


def vendor_rows(root, session, since):
    """Runs recorded by models.py; those CLIs do not report tokens in a common way."""
    path = root / "runs.jsonl"
    return [row for row in (read_lines(path) if path.is_file() else [])
            if (not session or row.get("session") == session)
            and (not since or parse_time(row["ended"]) >= since)]


def module_totals(claude):
    """Tokens and agents of each module: its coordinators plus every agent below them."""
    module = {r["id"]: m.group(1) for r in claude if (m := MODULE_LABEL.match(r["label"]))}
    parents = {r["id"]: r["parent"] for r in claude if "id" in r}
    totals = {}
    for row in claude:
        at = row.get("id")
        while at and at not in module:
            at = parents.get(at)
        if at:
            total = totals.setdefault(module[at], {"tokens": 0, "agents": 0, "coordinators": 0,
                                                   "coordinator_minutes": 0})
            total["tokens"] += row["tokens"]
            if row["id"] in module:
                total["coordinators"] += 1
                total["coordinator_minutes"] = round(total["coordinator_minutes"] + row["minutes"], 1)
            else:
                total["agents"] += 1
    return totals


def is_stalled(row, claude, limits):
    """Quiet for too long; a module coordinator may be quiet while an agent of its own works."""
    waiting = any(r.get("parent") == row["id"] and not r["finished"] for r in claude)
    return not row["finished"] and not waiting and row["quiet_minutes"] > limits["max_agent_minutes"]


def summarize(claude, vendors, limits):
    """The figures the coordinator reports, and the agents that broke a limit."""
    started = [r for r in claude if r["label"] != "coordinator"]
    leads = [r for r in started if MODULE_LABEL.match(r["label"])]
    agents = [r for r in started if r not in leads]
    tokens = sum(r["tokens"] for r in claude)
    tasks = Counter(m.group() for r in [*agents, *vendors] if (m := re.match(r"T-\d+", r["label"])))
    long = [r for r in agents if r["steps"] > limits["max_agent_steps"]
            or r["minutes"] > limits["max_agent_minutes"]]
    long += [r for r in leads if r["steps"] > limits["max_coordinator_steps"]]
    return {
        "agents": len(agents), "vendor_runs": len(vendors), "tokens": tokens,
        "reread_share": round(sum(r["reread"] for r in claude) / tokens, 2) if tokens else 0,
        "coordinator_share": round(sum(r["tokens"] for r in claude if r not in started) / tokens, 2)
        if tokens else 0,
        "median_start_context": int(median(r["start_context"] for r in agents)) if agents else 0,
        "over_limit": [r["label"] for r in long],
        "over_limit_share": round(sum(r["tokens"] for r in long) / tokens, 2) if tokens else 0,
        "stalled": [r["label"] for r in started if is_stalled(r, claude, limits)],
        "module_coordinators": len(leads), "modules": module_totals(claude),
        "vendor_failures": [r["label"] for r in vendors if r["exit_code"] != 0],
        "many_runs": [f"{task} ({n})" for task, n in tasks.items() if n > 4],
    }


def findings(total, limits):
    """What the numbers say could be cheaper; the coordinator turns these into proposals."""
    found = []
    if total["over_limit"]:
        found.append(f"{len(total['over_limit'])} agents passed their limit of steps or minutes and used "
                     f"{total['over_limit_share']:.0%} of the tokens: split those tasks")
    if total["median_start_context"] > HEAVY_START:
        found.append(f"agents start with {total['median_start_context']:,} tokens before any work: "
                     "use an agent type with fewer tools (README, Lean agents)")
    if total["coordinator_share"] > 0.4:
        found.append(f"the coordinator's own conversation used {total['coordinator_share']:.0%} of "
                     "the tokens: shorter replies, fewer steps, or continue in a new session")
    for key, text in (("stalled", "agents went quiet without finishing"),
                      ("vendor_failures", "vendor runs failed or timed out"),
                      ("many_runs", "tasks needed more than four runs")):
        if total[key]:
            found.append(f"{text}: {', '.join(total[key])}")
    return found


def show_reviews(stats):
    """The whole project's record, because one run has too few reviews to judge them by."""
    first = stats["first"]
    if first["total"]:
        passed = first["total"] - first["changes"]
        print(f"first review: {passed} of {first['total']} tasks passed ({passed / first['total']:.0%})")
    for kind, name in (("second", "second review of a task"), ("module", "second review of a module")):
        if stats[kind]["total"]:
            print(f"{name}: {stats[kind]['changes']} of {stats[kind]['total']} found something "
                  "the first review missed")


def show(claude, vendors, total, limits):
    """A short text report, because the coordinator pays for every line it reads."""
    if claude:
        print(f"tokens: {total['tokens']:,} ({total['reread_share']:.0%} re-read, "
              f"{total['coordinator_share']:.0%} by the coordinator itself)")
    else:
        print("tokens: not measured (no Claude Code transcript for this session)")
    print(f"agents: {total['agents']}, starting at {total['median_start_context']:,} tokens (median)")
    print(f"vendor runs: {total['vendor_runs']} (time only, tokens not measured)")
    for name, m in total["modules"].items():
        print(f"module {name}: {m['tokens']:,} tokens, {m['agents']} agents, {m['coordinators']} "
              f"coordinator(s) for {m['coordinator_minutes']} min")
    for name in ("over_limit", "stalled", "vendor_failures"):
        print(f"{name}: {', '.join(total[name]) or 'none'}")
    print("most expensive:")
    for r in sorted(claude, key=lambda r: -r["tokens"])[:TOP]:
        print(f"  {r['tokens']:>13,}  {r['steps']:>4} steps  {r['minutes']:>6} min  "
              f"{r['model']}  {r['label']}")
    for r in sorted(vendors, key=lambda r: -r["seconds"])[:TOP]:
        print(f"  {'not measured':>13}  {r['seconds'] / 60:.1f} min  {r['vendor']}  {r['label']}")
    choice = optimize_setting()
    print(f"optimize: {choice}")
    if choice == "on":
        for line in findings(total, limits) or ["nothing stands out"]:
            print(f"- {line}")


def main(argv=None):
    """Measure, save the numbers in the ledger and print the summary."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root")
    parser.add_argument("--project")
    parser.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID", ""))
    parser.add_argument("--since", help="ISO time; default: when this session first loaded the coordinator skill")
    args = parser.parse_args(argv)
    try:
        root = resolve_root(args)
        if not (root / "LEDGER.md").is_file():
            raise LedgerError(f"no ledger at {root}; run ledger.py init first")
        current = datetime.now(timezone.utc)
        since = parse_time(args.since) if args.since else coordinator_start(args.session)
        limits = settings(root)
        claude = claude_rows(args.session, since, current)
        vendors = vendor_rows(root, args.session, since)
        total = summarize(claude, vendors, limits)
        reviews = review_stats(root)
        first = min((r["started"] for r in claude), default=current.isoformat())
        name = f"{first[:16].replace(':', '')}-{args.session[:8] or 'no-session'}.json"
        (root / "traces").mkdir(exist_ok=True)
        write_atomic(root / "traces" / name, json.dumps(
            {"measured": current.isoformat(), "total": total, "reviews": reviews, "agents": claude, "runs": vendors},
            indent=1) + "\n")
        show(claude, vendors, total, limits)
        show_reviews(reviews)
        print(f"saved: {root / 'traces' / name}")
    except (LedgerError, OSError, UnicodeError) as err:
        print(f"error: {' '.join(str(err).split())}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
