#!/usr/bin/env python3
"""Describe who did what in a run, for the Agents view of a report.

Joins what run_trace.py measures (model, tokens, minutes) with what the ledger knows (task, review verdicts,
evidence, gaps) and writes agents.json into the report's folder, where report.py picks it up. Nothing is guessed:
what neither source records is left out, and the page says so.

Usage: agent_map.py <report folder> [--since ISO_TIME]
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ledger_store import LedgerError, all_items, load, resolve_root, section_text, write_atomic
from run_trace import MODULE_LABEL, claude_rows, coordinator_start, parse_time, vendor_rows

DID_MAX = 280
# The first pattern that fits the label wins; a label with a task id and none of these words is a build.
KIND_WORDS = (("review", r"review|T-\d+-re?\b|T-\d+-r\d"), ("vote", r"council|\bvot(e|er)\b|^v\d+$"), ("sweep", r"\bsweep\b"),
              ("scout", r"\bscout|\bexplor|^read\b|\binvestigat"), ("integrate", r"\bintegrat|\bmerge\b|\bjoin\b|\bcombine\b"))


def kind_of_label(label, mode=""):
    """What an agent was for, from the name the coordinator gave it."""
    if mode == "review":
        return "review"
    found = next((kind for kind, words in KIND_WORDS if re.search(words, label, re.IGNORECASE)), None)
    return found or ("build" if re.search(r"T-\d+", label) else "other")


def one_agent(row, index):
    """The same shape for a Claude agent and for a run of another vendor."""
    label = row["label"]
    if "ended" in row:  # models.py records when a run ended and how long it took
        started = parse_time(row["ended"]) - timedelta(seconds=row["seconds"])
        agent = {"id": f"run-{index}", "vendor": row["vendor"], "model": row["model"], "minutes": round(row["seconds"] / 60, 1)}
        if row["exit_code"] != 0:
            agent["state"] = "failed"
    else:
        started = parse_time(row["started"])
        agent = {"id": row.get("id") or f"agent-{started:%Y%m%dT%H%M%S%f}-{index}", "vendor": "claude", "model": row["model"],
                 "tokens": row["tokens"], "minutes": row["minutes"]}
        if not row["finished"]:
            agent["state"] = "unfinished"
    module = MODULE_LABEL.match(label)
    kind = "coordinator" if module or label == "coordinator" else kind_of_label(label, row.get("mode", ""))
    agent.update(name=label, kind=kind, started=started.isoformat())
    if module:
        agent["module"] = module.group(1)
    return {**agent, "parent": row.get("parent", ""), "tasks": list(dict.fromkeys(re.findall(r"T-\d{3,}", label)))}


def dated_blocks(text, heads):
    """Entries of a ledger section as (time, match, text), oldest first."""
    found = list(re.finditer(heads, text, re.MULTILINE))
    entries = []
    for at, match in enumerate(found):
        body = text[match.end():found[at + 1].start() if at + 1 < len(found) else len(text)]
        stamp = match.groupdict().get("time") or (re.match(r"\s*(\S+)", body) or [None, ""])[1]
        body = body if "time" in match.groupdict() else body.strip().partition("\n")[2]
        try:
            entries.append((parse_time(stamp), match, " ".join(body.split())))
        except LedgerError:
            continue
    return entries


def take_after(entries, started):
    """Remove and return the first entry written after an agent started; ledger times have no seconds."""
    floor = started.replace(second=0, microsecond=0)
    for index, entry in enumerate(entries):
        if entry[0] >= floor:
            return entries.pop(index)
    return None


def shorten(text):
    return text if len(text) <= DID_MAX else text[:DID_MAX - 1].rstrip() + "…"


def follow_task(task, body, agents):
    """Walk one task in time order: who built it, what each review said, and who fixed it again."""
    reviews = dated_blocks(section_text(body, "Review notes"), r"^### Round \d+ — (?P<by>.*) — (?P<verdict>pass|changes)$")
    proofs = dated_blocks(section_text(body, "Evidence"), r"^- (?P<time>\d{4}-\d\d-\d\dT\d\d:\d\dZ) ")
    built = checked = None
    rounds = {"build": 0, "review": 0}
    for agent in agents:
        own = agent["tasks"][0] == task["id"]
        if agent["kind"] == "review":
            if built:
                agent["from"].append(built["id"])
            if own:
                rounds["review"] += 1
                agent["round"] = rounds["review"]
                if note := take_after(reviews, parse_time(agent["started"])):
                    agent["verdict"] = note[1]["verdict"]
                    agent["did"] = shorten(note[2])
            checked = agent
        elif own and agent["kind"] in ("build", "integrate"):
            rounds["build"] += 1
            agent["round"] = rounds["build"]
            if checked:
                agent["from"].append(checked["id"])
                agent["kind"] = "fix"
            elif built:
                agent["from"].append(built["id"])
            if proof := take_after(proofs, parse_time(agent["started"])):
                agent["did"] = shorten(proof[2])
            built = agent


def describe(root, claude, vendors):
    """Agents and tasks of one run, linked by who used whose result."""
    rows = [one_agent(row, index) for index, row in enumerate([*claude, *vendors])]
    main = next((a for a in rows if a["kind"] == "coordinator" and not a.get("module")), None)
    if main is None:  # run by another tool: only its vendor runs were recorded
        main = {"id": "main", "name": "coordinator", "kind": "coordinator", "tasks": [], "started": ""}
        rows.insert(0, main)
    ids = {a["id"] for a in rows}
    known = {t["id"]: t for t in all_items(root, "tasks")}
    fixes = {task: gap for gap in all_items(root, "gaps") for task in [*gap.get("fix_tasks", []), gap.get("fix_task", "")] if task}
    by_id = {a["id"]: a for a in rows}
    for agent in rows:
        agent["from"] = []
        agent["tasks"] = [t for t in agent["tasks"] if t in known]
        if agent is not main and agent["parent"] not in ids:  # a vendor run does not say which coordinator started it
            module = known[agent["tasks"][0]].get("module") if agent["tasks"] else None
            leads = [a for a in rows if module and a.get("module") == module and a["started"] <= agent["started"]]
            agent["parent"] = max(leads, key=lambda a: a["started"])["id"] if leads and agent not in leads else main["id"]
    rows[1:] = sorted((a for a in rows if a is not main), key=lambda a: a["started"])
    rows[0] = main
    used = list(dict.fromkeys(t for a in rows for t in a["tasks"]))
    for task in used:
        follow_task(known[task], load(root, task)[2], [a for a in rows if task in a["tasks"]])
    last = {a["tasks"][0]: a["id"] for a in rows if a["tasks"]}
    for agent in rows:
        task = known.get(agent["tasks"][0]) if agent["tasks"] else None
        above = by_id.get(agent.get("parent", ""), {})
        module = agent.get("module") or (task or {}).get("module") or above.get("module")
        if module:
            agent["module"] = module
        if task:
            agent["task"] = task["id"]
            if agent.get("round") == 1 and agent["kind"] == "build":
                agent["from"] += [last[b] for b in task.get("blocked_by", []) if b in last]
        elif agent["kind"] == "review":  # a module's second review reads every task of the module it names
            named = {t.get("module") for t in known.values() if t.get("module") and t["module"].lower() in agent["name"].lower()}
            agent["from"] += [last[t] for t in used if known[t].get("module") in named]
            if len(named) == 1:
                agent["module"] = named.pop()
    for agent in rows:
        agent["from"] = [i for i in dict.fromkeys(agent["from"]) if i != agent["id"]]
        for key in ("tasks", "started"):
            agent.pop(key, None)
    tasks = [{"id": t, "title": known[t]["title"], "status": known[t]["status"],
              **({"module": known[t]["module"]} if known[t].get("module") else {}),
              **({"fixes": fixes[t]["id"]} if t in fixes else {})} for t in used]
    return {"agents": [{k: v for k, v in a.items() if v not in ("", [], None)} for a in rows], "tasks": tasks}


def keep_words(new, path):
    """What the coordinator wrote by hand in an earlier file stays."""
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
        words = {a["id"]: a["did"] for a in old["agents"] if a.get("did")}
    except (OSError, ValueError, KeyError, TypeError):
        return new
    if isinstance(old.get("summary"), str):
        new["summary"] = old["summary"]
    for agent in new["agents"]:
        if agent["id"] in words:
            agent["did"] = words[agent["id"]]
    return new


def measured(root, session, since=None):
    """Agents and tasks of this session's run; without a transcript the coordinator stands there without numbers."""
    since = since or coordinator_start(session)
    claude, vendors = claude_rows(session, since, datetime.now(timezone.utc)), vendor_rows(root, session, since)
    return describe(root, claude, vendors)


def without_result(found):
    return [f"{a['id']} ({a['name']})" for a in found["agents"] if not a.get("did")]


def main(argv=None):
    """Write agents.json and name the agents whose result is still missing."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", help="the report's folder, for example <ledger>/reports/R-001")
    parser.add_argument("--root")
    parser.add_argument("--project")
    parser.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID", ""))
    parser.add_argument("--since", help="ISO time; default: when this session first loaded the coordinator skill")
    args = parser.parse_args(argv)
    try:
        root = resolve_root(args)
        if not (root / "LEDGER.md").is_file():
            raise LedgerError(f"no ledger at {root}; run ledger.py init first")
        path = Path(args.folder) / "agents.json"
        found = measured(root, args.session, parse_time(args.since) if args.since else None)
        path.parent.mkdir(parents=True, exist_ok=True)
        found = keep_words(found, path)
        write_atomic(path, json.dumps(found, ensure_ascii=False, indent=1) + "\n")
    except (LedgerError, OSError, UnicodeError) as error:
        print(f"error: {' '.join(str(error).split())}", file=sys.stderr)
        return 2
    print(f"saved: {path} ({len(found['agents'])} agents, {len(found['tasks'])} tasks)")
    if missing := without_result(found):
        print("no result in the ledger, write one line in 'did' for: " + "; ".join(missing))
    return 0


if __name__ == "__main__":
    sys.exit(main())
