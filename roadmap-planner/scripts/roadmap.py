#!/usr/bin/env python3
"""Schedule and render a roadmap.

The agent writes roadmap.json (plain data). This script validates it, computes the
schedule, stamps what each version added or changed, and fills assets/roadmap.html.

Usage: roadmap.py render path/to/roadmap.json   writes vN.json and vN.html next to it
       roadmap.py check  path/to/roadmap.json   validates and prints the schedule
       roadmap.py report path/to/report.json    prints the tasks of a coordinator report (.json or .html), writing nothing
       roadmap.py agents path/to/roadmap.json --session ID   adds the agents of a past session to the newest page
"""
import argparse
import calendar
import datetime
import graphlib
import hashlib
import html
import json
import os
import re
import secrets
import sys
from pathlib import Path

import run_agents

TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "roadmap.html"
DATA_MARK = "/*ROADMAP_DATA*/null"
TITLE_MARK = "__ROADMAP_TITLE__"
LANG_MARK = "__ROADMAP_LANG__"
LEVELS = ("high", "medium", "low")
# shortcut: bounds that keep the page drawable; raise them if a real roadmap ever hits one
MAX_UNITS = 2000
MAX_ENTRIES = 300

TOP_TEXT = ("id", "title", "project", "date", "summary", "start")
TOP_LISTS = ("asks", "guidelines", "assumptions")
CHOICES = {"lang": ("en", "es"), "mode": ("given", "explore"), "unit": ("day", "week", "month")}
ITEM_CHOICES = {"impact": LEVELS, "confidence": LEVELS, "status": ("planned", "in-progress", "done"),
                "source": ("given", "proposed")}
# list name: (required text, optional text)
ENTRIES = {
    "goals": (("id", "title"), ("measure",)),
    "items": (("id", "title"), ("goal", "track", "why", "done_when", "risk", "evidence", "progress")),
    "milestones": (("id", "title"), ("outcome", "due")),
    "later": (("id", "title"), ("reason",)),
}


MAX_LINKS = 24  # more cannot be read in the overview diagram
OVERVIEW_FIELDS = "headline (text), fits (text), use_cases (list of 1 to 8 short texts)"


class RoadmapError(Exception):
    pass

AGENT_KINDS = ("coordinator", "scout", "vote", "build", "review", "fix", "integrate", "sweep", "other")
AGENT_CHOICES = {"kind": AGENT_KINDS, "verdict": ("pass", "changes"), "state": ("failed", "unfinished")}
AGENTS_MAX = 600


def is_int(value, low, high):
    return type(value) is int and low <= value <= high


def parse_date(value):
    if not (isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", value)):
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return None


def agents_errors(found):
    """Check the data of the Agents view, because a broken link there would draw a false story."""
    if not isinstance(found, dict) or not isinstance(found.get("agents"), list) or not isinstance(found.get("tasks", []), list):
        return ["agents: needs an object with a list 'agents' and, if there are tasks, a list 'tasks'"]
    agents, tasks = found["agents"], found.get("tasks", [])
    if not all(isinstance(one, dict) for one in [*agents, *tasks]) or len(agents) > AGENTS_MAX:
        return [f"agents: 'agents' and 'tasks' hold objects, at most {AGENTS_MAX} agents"]
    errors = [] if isinstance(found.get("summary", ""), str) else ["agents: 'summary' must be text"]
    for name, entries, keys, needed in (("agents", agents, ("id", "name", "kind", "vendor", "model", "parent", "task", "module", "verdict", "state", "did"), ("id", "name", "kind")),
                                        ("tasks", tasks, ("id", "title", "status", "module", "fixes"), ("id", "title"))):
        for index, one in enumerate(entries):
            errors.extend(f"agents: {name}[{index}] '{key}' must be text" for key in keys if not isinstance(one.get(key, ""), str))
            errors.extend(f"agents: {name}[{index}] needs '{key}'" for key in needed if not one.get(key))
        if len({str(one.get("id")) for one in entries}) != len(entries):
            errors.append(f"agents: two {name} have the same id")
    ids, task_ids = [one.get("id") for one in agents], [one.get("id") for one in tasks]
    for index, one in enumerate(agents):
        where = f"agents: agents[{index}]"
        errors.extend(f"{where} {key} must be one of {allowed}" for key, allowed in AGENT_CHOICES.items() if one.get(key, allowed[0]) not in allowed)
        for key in ("tokens", "minutes", "round"):
            value = one.get(key, 0)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value < 1e15:
                errors.append(f"{where} '{key}' must be a number, or left out when it was not measured")
        links = one.get("from", [])
        if not isinstance(links, list) or any(link not in ids for link in links):
            errors.append(f"{where} 'from' must be a list of ids of other agents")
        if one.get("parent") and one["parent"] not in ids:
            errors.append(f"{where} 'parent' is not the id of an agent")
        if one.get("task") and one["task"] not in task_ids:
            errors.append(f"{where} 'task' is not in 'tasks'")
    return errors


def validate(raw):
    """Return the known fields of a valid roadmap, or raise with every problem found."""
    errors = []
    if not isinstance(raw, dict):
        raise RoadmapError("the roadmap must be a JSON object")

    def text(where, obj, key, out, required=False):
        value = obj.get(key)
        if value is None or value == "":
            if required:
                errors.append(f"{where}{key} is required")
        elif not isinstance(value, str):
            errors.append(f"{where}{key} must be text")
        else:
            out[key] = value

    def strings(where, obj, key, out):
        value = obj.get(key)
        if value is None:
            return
        if not (isinstance(value, list) and all(isinstance(v, str) and v for v in value)):
            errors.append(f"{where}{key} must be a list of non-empty texts")
        elif value:
            out[key] = value

    def choice(where, obj, key, allowed, out):
        value = obj.get(key)
        if value is None:
            return
        if value not in allowed:
            errors.append(f"{where}{key} must be one of: {', '.join(allowed)}")
        else:
            out[key] = value

    def number(where, obj, key, out, low, high, required=False):
        value = obj.get(key)
        if value is None:
            if required:
                errors.append(f"{where}{key} is required")
        elif not is_int(value, low, high):
            errors.append(f"{where}{key} must be a whole number from {low} to {high}")
        else:
            out[key] = value

    data = {}
    for key in TOP_TEXT:
        text("", raw, key, data, key in ("id", "title", "summary"))
    for key in TOP_LISTS:
        strings("", raw, key, data)
    for key, allowed in CHOICES.items():
        choice("", raw, key, allowed, data)
    number("", raw, "capacity", data, 1, 100)
    if "start" in data and not parse_date(data["start"]):
        errors.append("start must be a date like 2027-01-04")

    for name, (required, optional) in ENTRIES.items():
        value = raw.get(name)
        value = [] if value is None else value
        if not isinstance(value, list) or not all(isinstance(e, dict) for e in value):
            errors.append(f"{name} must be a list of objects")
            continue
        if len(value) > MAX_ENTRIES:
            errors.append(f"{name} holds more than {MAX_ENTRIES} entries")
            continue
        seen, data[name] = set(), []
        for index, entry in enumerate(value):
            ident = entry.get("id")
            where = f"{name}[{ident if isinstance(ident, str) and ident else index}]."
            out = {}
            for key in required:
                text(where, entry, key, out, True)
            for key in optional:
                text(where, entry, key, out)
            if name in ("items", "milestones"):
                strings(where, entry, "needs", out)
            if name == "items":
                for key, allowed in ITEM_CHOICES.items():
                    choice(where, entry, key, allowed, out)
                number(where, entry, "duration", out, 1, MAX_UNITS, True)
                number(where, entry, "priority", out, 1, 10**6)
                number(where, entry, "at", out, 0, MAX_UNITS)
            if "id" in out and out["id"] in seen:
                errors.append(f"{name}: duplicate id {out['id']}")
            seen.add(out.get("id"))
            data[name].append(out)

    overview = raw.get("overview")
    if not isinstance(overview, dict):
        errors.append(f"overview is required: add an object with {OVERVIEW_FIELDS}")
    else:
        out = data["overview"] = {}
        for key in ("headline", "fits"):
            text("overview.", overview, key, out, True)
        cases = overview.get("use_cases")
        if not (isinstance(cases, list) and 1 <= len(cases) <= 8 and all(isinstance(c, str) and c for c in cases)):
            errors.append("overview.use_cases must be a list of 1 to 8 non-empty texts")
        else:
            out["use_cases"] = cases
        parts, known = overview.get("parts"), set()
        if parts is not None:
            if not (isinstance(parts, list) and 2 <= len(parts) <= 12 and all(isinstance(p, dict) for p in parts)):
                errors.append("overview.parts must be a list of 2 to 12 objects")
            else:
                out["parts"] = []
                for index, part in enumerate(parts):
                    where, entry = f"overview.parts[{index}].", {}
                    for key in ("id", "label"):
                        text(where, part, key, entry, True)
                    text(where, part, "note", entry)
                    for key in ("new", "changed"):
                        if part.get(key) is not None and not isinstance(part[key], bool):
                            errors.append(f"{where}{key} must be true or false")
                        elif part.get(key):
                            entry[key] = True
                    if "new" in entry and "changed" in entry:
                        errors.append(f"{where}new and changed exclude each other")
                    text(where, part, "why", entry, "new" in entry or "changed" in entry)
                    if entry.get("id") in known:
                        errors.append(f"overview.parts: duplicate id {entry['id']}")
                    if "id" in entry:
                        known.add(entry["id"])
                    same = next((p.get("id") for p in out["parts"] if "why" in entry and p.get("why", "").casefold().split() == entry["why"].casefold().split()), None)
                    if same:
                        errors.append(f"{where}why: same reason as {same}; give the reason of this part")
                    out["parts"].append(entry)
            text("overview.", overview, "why", out, True)
        links = overview.get("links")
        if links is not None:
            if not (isinstance(links, list) and len(links) <= MAX_LINKS and all(isinstance(e, dict) for e in links)):
                errors.append(f"overview.links must be a list of at most {MAX_LINKS} objects")
            else:
                out["links"] = []
                for index, link in enumerate(links):
                    where, entry = f"overview.links[{index}].", {}
                    for key in ("from", "to"):
                        text(where, link, key, entry, True)
                        if key in entry and entry[key] not in known:
                            errors.append(f"{where}{key}: unknown part id {entry[key]}")
                    text(where, link, "label", entry)
                    if "from" in entry and entry.get("from") == entry.get("to"):
                        errors.append(f"{where}to must differ from from")
                    if any((entry.get("from"), entry.get("to")) == (e.get("from"), e.get("to")) for e in out["links"]):
                        errors.append(f"{where}repeats an earlier link; merge their labels")
                    out["links"].append(entry)
        if not errors:
            marked = {p["id"] for p in out.get("parts", []) if "new" in p or "changed" in p}
            touched = {end for e in out.get("links", []) if {e["from"], e["to"]} & marked for end in (e["from"], e["to"])}
            for part in out.get("parts", []):
                if part["id"] not in touched:
                    errors.append(f"overview.parts: {part['id']} has no link to a new or changed part; link it or leave it out")

    if raw.get("agents") is not None:
        found = agents_errors(raw["agents"])
        errors.extend(found)
        if not found:
            data["agents"] = raw["agents"]

    items = data.get("items", [])
    if not items and isinstance(raw.get("items") or [], list):
        errors.append("items must hold at least one item")
    ids = {i.get("id") for i in items}
    goals = {g.get("id") for g in data.get("goals", [])}
    for name in ("items", "milestones"):
        for entry in data.get(name, []):
            needs = entry.get("needs", [])
            for need in sorted(set(needs)):
                if need not in ids:
                    errors.append(f"{name}[{entry.get('id')}].needs: unknown item id {need}")
                if needs.count(need) > 1:
                    errors.append(f"{name}[{entry.get('id')}].needs: duplicate id {need}")
    for item in items:
        if "goal" in item and item["goal"] not in goals:
            errors.append(f"items[{item.get('id')}].goal: unknown goal id {item['goal']}")
    for stone in data.get("milestones", []):
        if "due" not in stone:
            continue
        if not parse_date(stone["due"]):
            errors.append(f"milestones[{stone.get('id')}].due must be a date like 2027-03-01")
        elif not raw.get("start"):
            errors.append(f"milestones[{stone.get('id')}].due needs a start date in the roadmap")
        if not stone.get("needs"):
            errors.append(f"milestones[{stone.get('id')}].due needs at least one item in needs")

    graph = {i.get("id"): [n for n in i.get("needs", []) if n in ids] for i in items}
    try:
        tuple(graphlib.TopologicalSorter(graph).static_order())
    except graphlib.CycleError as error:
        path = error.args[1]
        if path[1] not in graph[path[0]]:  # orient the path so that each id needs the next one
            path = path[::-1]
        errors.append("prerequisite cycle: " + " needs ".join(map(str, path)))

    try:
        json.dumps(data, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        errors.append("the text holds a broken unicode character (a lone surrogate)")
    if errors:
        raise RoadmapError("\n".join(errors))
    return data


def place(items, capacity, pins_first):
    """Serial schedule: pins reserve their lanes, then the best ready item takes the earliest free slot.

    A prerequisite ranks as high as the most important item that depends on it, directly or not.

    Returns ({id: (start, lane)}, errors). With pins_first, prerequisites of a pin go ahead of priority.
    """
    by_id = {i["id"]: i for i in items}
    lanes = [[] for _ in range(capacity)]  # (start, end) per lane
    placed, errors = {}, []

    def fits(lane, start, length):
        return all(start + length <= a or start >= b for a, b in lanes[lane])

    def book(item, start, lane):
        lanes[lane].append((start, start + item["duration"]))
        placed[item["id"]] = (start, lane)

    for item in sorted((i for i in items if "at" in i), key=lambda i: i["at"]):
        free = [n for n in range(capacity) if fits(n, item["at"], item["duration"])]
        if free:
            book(item, item["at"], free[0])
        else:
            errors.append(f"items[{item['id']}].at: the pin at {item['at']} exceeds capacity {capacity}")
            placed[item["id"]] = (item["at"], 0)

    urgent = {}  # id: earliest pin that waits for it
    if pins_first:
        for item in items:
            if "at" in item:
                stack = list(item.get("needs", []))
                while stack:
                    need = stack.pop()
                    if urgent.get(need, MAX_UNITS + 1) > item["at"]:
                        urgent[need] = item["at"]
                        stack += by_id[need].get("needs", [])

    best = {i["id"]: (i.get("priority", 10**9), LEVELS.index(i["impact"]) if "impact" in i else len(LEVELS))
            for i in items}
    for item in items:
        rank, stack = best[item["id"]], list(item.get("needs", []))
        while stack:
            need = stack.pop()
            if rank < best[need]:  # a need that already ranks this high has passed it on, or will
                best[need] = rank
                stack += by_id[need].get("needs", [])
    order = {i["id"]: (urgent.get(i["id"], MAX_UNITS + 1), *best[i["id"]], n) for n, i in enumerate(items)}
    waiting = [i for i in items if i["id"] not in placed]
    done = set()  # pins count as ready only once their own prerequisites are settled
    pinned = [i for i in items if "at" in i]
    while waiting or pinned:
        for item in [p for p in pinned if all(n in done for n in p.get("needs", []))]:
            done.add(item["id"])
            pinned.remove(item)
        ready = [i for i in waiting if all(n in done for n in i.get("needs", []))]
        if not ready:
            continue
        item = min(ready, key=lambda i: order[i["id"]])
        after = max((placed[n][0] + by_id[n]["duration"] for n in item.get("needs", [])), default=0)
        options = []
        for lane in range(capacity):
            start = min(s for s in [after] + [b for _, b in lanes[lane] if b > after]
                        if fits(lane, s, item["duration"]))
            last = max((b for _, b in lanes[lane] if b <= start), default=0)
            options.append((start, -last, lane))  # earliest, then the lane that leaves the smallest gap
        start, _, lane = min(options)
        book(item, start, lane)
        waiting.remove(item)
        done.add(item["id"])

    for item in items:
        if "at" in item:
            for need in item.get("needs", []):
                end = placed[need][0] + by_id[need]["duration"]
                if end > item["at"]:
                    errors.append(f"items[{item['id']}].at: the pin at {item['at']} starts before "
                                  f"{need} ends (at {end})")
    return placed, errors


def workday(start, offset):
    """The working day (Monday to Friday) that is offset working days after the first one on or after start."""
    start += datetime.timedelta(days=(7 - start.weekday()) if start.weekday() > 4 else 0)
    weeks, day = divmod(start.weekday() + offset, 5)
    return start + datetime.timedelta(days=weeks * 7 + day - start.weekday())


def unit_start(start, unit, offset):
    if unit == "day":
        return workday(start, offset)
    if unit == "week":
        return start + datetime.timedelta(weeks=offset)
    year, month = divmod(start.year * 12 + start.month - 1 + offset, 12)
    return datetime.date(year, month + 1, min(start.day, calendar.monthrange(year, month + 1)[1]))


def last_day(start, unit, offset):
    """The last working day (Monday to Friday) of unit number offset."""
    if unit == "day":
        return workday(start, offset)
    last = unit_start(start, unit, offset + 1) - datetime.timedelta(days=1)
    return last - datetime.timedelta(days=max(0, last.weekday() - 4))


def schedule(data):
    """Add the computed fields to a copy of the validated data.

    Items get s (start offset), lane, slack, wave, critical, start and end. start and end are
    ISO dates (first and last working day) or, without a start date, unit offsets.
    """
    items = [dict(i) for i in data["items"]]
    by_id = {i["id"]: i for i in items}
    capacity, unit = data.get("capacity", 1), data.get("unit", "week")
    placed, errors = place(items, capacity, False)
    if errors:
        placed, errors = place(items, capacity, True)
    if errors:
        raise RoadmapError("\n".join(errors))
    for item in items:
        item["s"], item["lane"] = placed[item["id"]]
    end = max(i["s"] + i["duration"] for i in items)
    if end > MAX_UNITS:
        raise RoadmapError(f"the schedule is {end} {unit}s long; the limit is {MAX_UNITS}, use a longer unit")

    for item in sorted(items, key=lambda i: i["s"]):  # a prerequisite always starts earlier
        item["wave"] = 1 + max((by_id[n]["wave"] for n in item.get("needs", [])), default=0)

    follows = {i["id"]: [j for j in items if i["id"] in j.get("needs", [])] for i in items}
    for lane in range(capacity):
        queue = sorted((i for i in items if i["lane"] == lane), key=lambda i: i["s"])
        for first, second in zip(queue, queue[1:]):
            follows[first["id"]].append(second)
    for item in sorted(items, key=lambda i: -i["s"]):
        # a pinned successor cannot move, so nothing may run into its start
        latest = min((j["s"] + (0 if "at" in j else j["slack"]) for j in follows[item["id"]]), default=end)
        item["slack"] = latest - item["s"] - item["duration"]
        item["critical"] = item["slack"] == 0

    start = parse_date(data.get("start"))
    for item in items:
        final = item["s"] + item["duration"] - 1
        item["start"] = workday(unit_start(start, unit, item["s"]), 0).isoformat() if start else item["s"]
        item["end"] = last_day(start, unit, final).isoformat() if start else final

    stones = []
    for stone in data.get("milestones", []):
        stone = dict(stone)
        if stone.get("needs"):
            stone["pos"] = max(by_id[n]["s"] + by_id[n]["duration"] for n in stone["needs"])
            stone["date"] = (last_day(start, unit, stone["pos"] - 1).isoformat() if start
                             else stone["pos"] - 1)
        stone["late"] = bool("due" in stone and "date" in stone and stone["date"] > stone["due"])
        stones.append(stone)

    out = dict(data, items=items, milestones=stones, unit=unit, capacity=capacity,
               span=end, end=last_day(start, unit, end - 1).isoformat() if start else end - 1)
    if start:
        out["axis"] = [unit_start(start, unit, k).isoformat() for k in range(end + 1)]
    return out


# the page's relative labels, for an end with no start date
UNIT_NAMES = {"en": {"day": "Day", "week": "Week", "month": "Month"},
              "es": {"day": "Día", "week": "Semana", "month": "Mes"}}


def progress_of(items):
    """How much of the plan is done, by duration: a long item weighs more than a short one. Started work counts as not done yet."""
    counts = {name: sum(i.get("status", "planned") == name for i in items) for name in ITEM_CHOICES["status"]}
    finished, total = sum(i["duration"] for i in items if i.get("status") == "done"), sum(i["duration"] for i in items)
    return {"percent_done": (200 * finished + total) // (2 * total), **counts}  # halves go up, as on the page


def doubts_of(data):
    """What the recorded progress contradicts: a wrong match or a date nobody updated shows up here."""
    items, unit = data["items"], data["unit"]
    done = {i["id"] for i in items if i.get("status") == "done"}
    doubts = [f"{i['id']} is done, but it needs {n}, which is not" for i in items if i["id"] in done for n in i.get("needs", []) if n not in done]
    start, today = parse_date(data.get("start")), parse_date(data.get("date"))
    if not start or not today:
        return doubts
    now = 0
    while now < MAX_UNITS and unit_start(start, unit, now + 1) <= today:
        now += 1
    for item in items:
        last, status = item["s"] + item["duration"] - 1, item.get("status", "planned")
        if status == "planned" and item["s"] < now:
            doubts.append(f"{item['id']} is planned, but it starts in the past: if it has not started, set its 'at' to {now} or later")
        elif status == "in-progress" and last < now:
            doubts.append(f"{item['id']} is in progress, but its duration is over: it lasts at least {now - item['s'] + 1}")
        elif status != "planned" and (item["s"] if status == "in-progress" else last) > now:
            doubts.append(f"{item['id']} is {status}, but its dates are in the future: today is offset {now}")
    return doubts


REPORT_KEYS = ("id", "kind", "title", "status", "flag", "detail", "note")


def read_report(path):
    """The tasks, gaps and decisions of a coordinator report, without its screenshots, diagrams and agents."""
    path = Path(path)
    if path.suffix.lower() in (".html", ".htm"):
        try:
            found = re.search(r'^const TEXT = (".*");$', path.read_text(encoding="utf-8"), re.M)
            report = json.loads(json.loads(found[1])) if found else None
        except (ValueError, RecursionError) as error:
            raise RoadmapError(f"cannot read {path}: {error}") from error
    else:
        report = read_json(path)
    if not (isinstance(report, dict) and report.get("kind") in ("proposal", "delivery")
            and isinstance(report.get("items", []), list) and all(isinstance(i, dict) for i in report.get("items", []))):
        raise RoadmapError(f"{path} is not a coordinator report: give its report.json, vN.json or vN.html")
    return {**{k: report[k] for k in ("id", "kind", "title", "version", "date", "summary", "asks") if report.get(k)},
            "items": [{k: i[k] for k in REPORT_KEYS if i.get(k)} for i in report.get("items", [])]}


def summary_of(data):
    end = data["end"]
    if isinstance(end, int):
        end = f"{UNIT_NAMES[data.get('lang', 'en')][data['unit']]} {end + 1}"
    return {"end": end, "critical": [i["id"] for i in data["items"] if i["critical"]],
            "late_milestones": [m["id"] for m in data["milestones"] if m["late"]],
            "progress": progress_of(data["items"]), **({"doubts": doubts} if (doubts := doubts_of(data)) else {})}


# Stamped and layout fields: a change in them alone is not a change of the entry.
NOT_COMPARED = {"added", "changed", "was", "s", "pos", "lane", "wave", "slack", "critical"}


def stamp_versions(data, previous, version, today):
    """Mark items and milestones as added or changed, keep old values, and list removed ones."""
    removed = list(previous.get("removed", [])) if previous else []
    for name in ("items", "milestones"):
        old = {e["id"]: e for e in previous[name]} if previous else {}
        for entry in data[name]:
            before = old.pop(entry["id"], None)
            if before is None:
                entry["added"] = entry["changed"] = version
                continue
            keys = [k for k in sorted(set(entry) | set(before))
                    if k not in NOT_COMPARED and entry.get(k) != before.get(k)]
            entry["added"] = before["added"]
            entry["changed"] = version if keys else before["changed"]
            was = {k: before.get(k) for k in keys} if keys else before.get("was")
            if was:
                entry["was"] = was
        current = {e["id"] for e in data[name]}
        removed = [r for r in removed if not (r["list"] == name and r["id"] in current)]
        removed += [{"list": name, "id": e["id"], "title": e["title"], "removed": version} for e in old.values()]
    data["removed"] = removed
    data["version"] = version
    data["versions"] = (previous["versions"] if previous else []) + [{"version": version, "date": today}]
    return data


def render_html(data):
    """Fill the template with the data as a JavaScript string that the page parses as JSON.

    Parsed JSON is plain data, and '<' is escaped so it can never close or comment out the script.
    """
    template = TEMPLATE.read_text(encoding="utf-8")
    payload = json.dumps(json.dumps(data, ensure_ascii=False, allow_nan=False), ensure_ascii=False)
    for char in "<\u2028\u2029":
        payload = payload.replace(char, f"\\u{ord(char):04x}")
    head, mark, tail = template.partition(DATA_MARK)  # split first, so a title that quotes the marker stays text
    if not mark:
        raise RoadmapError(f"template {TEMPLATE} has no data marker")
    head = head.replace(LANG_MARK, data.get("lang", "en"))
    return head.replace(TITLE_MARK, html.escape(f"{data['title']} v{data['version']}")) + payload + tail


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as error:
        raise RoadmapError(f"cannot read {path}: {error}") from error


def write_whole(path, text):
    """Write a new file beside the target and swap it in: no half-written report, and no writing through a link."""
    if path.is_symlink():
        raise RoadmapError(f"{path} is a symbolic link; remove it, a version file must be a real file")
    temp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    try:
        with open(temp, "x", encoding="utf-8") as file:
            file.write(text)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def computed(path):
    data = validate(read_json(path))
    try:
        return data, schedule(data)
    except (OverflowError, ValueError) as error:
        raise RoadmapError(f"dates run past the calendar: {error}") from error


PLANNER_DID = {"en": "Wrote this roadmap: {items} items, {milestones} milestones and {later} left for later.{alone}",
               "es": "Escribió este roadmap: {items} elementos, {milestones} hitos y {later} para después.{alone}"}
ALONE = {"en": " Worked alone, without starting other agents.", "es": " Trabajó solo, sin lanzar otros agentes."}


def agents_of(data, folder, session, earlier, now=None):
    """What the page behind the Agents button shows: measured from the session, in the planner's words where it wrote some."""
    try:
        recorded = run_agents.record(folder, session, now)
    except Exception as error:  # a transcript in a format this version does not know must not stop the roadmap
        print(f"roadmap.py: the agents could not be read: {error!r}", file=sys.stderr)
        recorded = None
    found = run_agents.combine(recorded, data.get("agents"), earlier)
    if recorded:
        lang, main = data.get("lang", "en"), found["agents"][0]
        main.setdefault("did", PLANNER_DID[lang].format(items=len(data["items"]), milestones=len(data["milestones"]), later=len(data.get("later", [])),
                                                        alone=ALONE[lang] if len(found["agents"]) == 1 else ""))
        for one in found["agents"][1:]:  # the same role in an earlier session
            if one["kind"] == "coordinator" and one["name"] == main["name"]:
                one["name"] += f" · v{data['version'] - 1}"
    if found and agents_errors(found):
        return data.get("agents")
    return found


def newest_version(folder):
    """Number and data of the last version made in a folder."""
    last = max((int(m[1]) for f in folder.iterdir() if (m := re.fullmatch(r"v([1-9]\d*)\.json", f.name))), default=0)
    previous = read_json(folder / f"v{last}.json") if last else None
    if previous is not None and not (isinstance(previous, dict) and {"hash", "versions", "items", "milestones"} <= set(previous)):
        raise RoadmapError(f"{folder / f'v{last}.json'} is not a roadmap version; use a folder of its own")
    return last, previous


def write_version(folder, data):
    page = render_html(data)
    write_whole(folder / f"v{data['version']}.html", page)
    write_whole(folder / f"v{data['version']}.json", json.dumps(data, ensure_ascii=False, indent=1))  # last: it marks the version as made


def told(data):
    """How many agents the page shows, and which of them still miss a line on what they found."""
    agents = (data.get("agents") or {}).get("agents", [])
    silent = [a["name"] for a in agents if not a.get("did")]
    return {"agents": len(agents), **({"agents_without_result": silent} if silent else {})}


def render(path):
    path = Path(path)
    source, data = computed(path)
    digest = hashlib.sha256(json.dumps(source, sort_keys=True).encode()).hexdigest()
    last, previous = newest_version(path.parent)
    changed = previous is None or previous["hash"] != digest
    if changed:
        data = stamp_versions(data, previous, last + 1, datetime.date.today().isoformat())
        data["hash"] = digest
        now = datetime.datetime.now(datetime.timezone.utc)
        if agents := agents_of(data, path.parent, os.environ.get("CLAUDE_CODE_SESSION_ID", ""), (previous or {}).get("agents"), now):
            data["agents"] = agents
        write_version(path.parent, data)
    else:
        data = previous
        if not (path.parent / f"v{last}.html").is_file():
            write_whole(path.parent / f"v{last}.html", render_html(data))
    return {"version": data["version"], "html": str(path.parent / f"v{data['version']}.html"), "changed": changed, **told(data), **summary_of(data)}


def add_agents(path, session):
    """Draw the newest version again with the agents of the session that made it; the plan stays as it was."""
    folder = Path(path).parent
    last, data = newest_version(folder)
    if not last:
        raise RoadmapError(f"no version in {folder}; render it first")
    if not run_agents.record(folder, session):
        raise RoadmapError(f"session {session!r} has no transcript here that shows work on {folder}")
    data["agents"] = agents_of({**data, "agents": None}, folder, session, data.get("agents"))
    write_version(folder, data)
    return {"version": last, "html": str(folder / f"v{last}.html"), **told(data)}


def check(path):
    data = computed(Path(path))[1]
    keys = ("id", "s", "duration", "start", "end", "lane", "slack", "wave", "critical")
    return {**summary_of(data), "items": [{k: i[k] for k in keys} for i in data["items"]],
            "milestones": [{k: m.get(k) for k in ("id", "date", "due", "late")} for m in data["milestones"]]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (("render", "write the next vN.html"), ("check", "validate and print the schedule")):
        sub.add_parser(name, help=text).add_argument("roadmap", help="path to roadmap.json")
    sub.add_parser("report", help="print the tasks of a coordinator report").add_argument("roadmap", metavar="report", help="path to its report.json, vN.json or vN.html")
    past = sub.add_parser("agents", help="add the agents of a past session to the newest page")
    past.add_argument("roadmap", help="path to roadmap.json")
    past.add_argument("--session", required=True, help="id of the Claude Code session that made it")
    args = parser.parse_args(argv)
    try:
        result = add_agents(args.roadmap, args.session) if args.command == "agents" else {"render": render, "check": check, "report": read_report}[args.command](args.roadmap)
    except (RoadmapError, OSError) as error:
        print(f"roadmap.py: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
