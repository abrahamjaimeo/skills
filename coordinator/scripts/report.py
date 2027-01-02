#!/usr/bin/env python3
"""Render a coordinator report.

The coordinator writes report.json (plain data). This script stamps every entry
with the version that added or last changed it, embeds screenshots, and fills
assets/report.html. The coordinator never writes HTML itself, so every report
has the same shape.

Usage: report.py render path/to/report.json [--out DIR]
Writes vN.json (stamped data) and vN.html next to report.json, prints both paths.
"""
import argparse
import base64
import datetime
import difflib
import hashlib
import html
import json
import os
import re
import secrets
import stat
import sys
import zlib
from collections import Counter
from pathlib import Path

import agent_map
from models import DEFAULT_MODEL, MODELS

PROVIDERS_LABEL = "Providers used"  # a stat of older reports; it now lives in the Agents view
TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "report.html"
DATA_MARK = "/*REPORT_DATA*/null"
TITLE_MARK = "__REPORT_TITLE__"
KINDS = ("proposal", "delivery")
ITEM_KINDS = ("task", "gap", "decision", "ruling")
IMPACT_RANK = {"high": 0, "medium": 1, "low": 2}
STAMP_KEYS = ("added", "changed", "was", "changes")
STAMPED_FIELDS = ("summary", "asks")
STATUSES = ("todo", "doing", "in-review", "changes-requested", "done", "parked",
            "open", "fixing", "closed", "deferred", "decided", "ambiguous")
CHART_TYPES = ("bar", "line")
STAMPED_LISTS = ("items", "sections", "stats")
MAX_SERIES = 4
REWORDED_RATIO = 0.6
ASK_CHARS_MAX = 5000
CHART_POINTS_MAX = 1000
ASK_WORK_MAX = 30_000_000  # characters compared, over all pairs of asks
ASK_PAIR_WORK = 100  # what looking at one pair costs, however short it is
CHART_VALUE_MAX = 1e300
MAP_STATES = ("added", "changed", "removed", "same")
MAP_LANES_MAX, MAP_NODES_MAX, MAP_EDGES_MAX = 5, 12, 24
AGENTS_FILE = "agents.json"
NO_AGENTS = "this delivery has no agents.json and this session shows no agents, so its Agents view is empty: run agent_map.py on the report's folder with --session (references/reports.md)"
NO_WHY_MAP = "this delivery has finished tasks and no Why Map: add a section with 'why_map' (references/reports.md)"
AGENT_KINDS = ("coordinator", "scout", "vote", "build", "review", "fix", "integrate", "sweep", "other")
AGENT_CHOICES = {"kind": AGENT_KINDS, "verdict": ("pass", "changes"), "state": ("failed", "unfinished")}
AGENTS_MAX = 600
SHOT_BYTES_MAX = 20 * 1024 * 1024
PNG_START, PNG_END = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR", b"\0\0\0\0IEND\xaeB`\x82"
JPEG_FRAMES = set(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}
REPORT_TEXT = ("id", "kind", "title", "summary", "project", "date")
ENTRY_TEXT = ("id", "kind", "title", "label", "value", "text", "detail", "note", "flag", "impact", "status",
              "owner", "reviewer", "rounds", "size", "tier", "mermaid")


class ReportError(Exception):
    """A problem in report.json that the coordinator must fix before rendering."""


def fingerprint(entry):
    """Hash an entry without its version stamps, so stamps never count as a change."""
    core = {k: v for k, v in entry.items() if k not in STAMP_KEYS}
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()


def shot_images(entry):
    """Map each screenshot of a section, by label, order among equal labels, and side, to its image."""
    images, seen = {}, Counter()
    for shot in entry.get("shots") or []:
        label = str(shot.get("label") or "screenshot")
        seen[label] += 1
        images.update({(label, seen[label], side): shot[side] for side in ("before", "after") if shot.get(side)})
    return images


def previous_values(new, old):
    """Return what an entry said before it changed: text and numbers in full, and the chart data.

    Old screenshots are only named, because embedding them again would double the size of the report.
    """
    was = {}
    for key, old_value in old.items():
        if key in STAMP_KEYS or key == "id" or new.get(key) == old_value:
            continue
        if not chart_errors("", old_value) if key == "chart" else isinstance(old_value, (str, int, float)):
            was[key] = old_value
    before, after = shot_images(old), shot_images(new)
    shots = {"replaced": [key for key in before if key in after and after[key] != before[key]],
             "removed": [key for key in before if key not in after]}
    if any(shots.values()):
        was["shots"] = {how: [f"{label}, {side}" if order == 1 else f"{label} ({order}), {side}" for label, order, side in keys]
                        for how, keys in shots.items() if keys}
    return was


def stamp_entries(new_entries, old_entries, version):
    """Mark each entry with the version that added it and the one that last changed it."""
    old_by_id = {entry["id"]: entry for entry in old_entries}
    stamped = []
    for entry in new_entries:
        previous = old_by_id.get(entry["id"])
        if previous is None:
            stamped.append({**entry, "added": version, "changed": version, "changes": [version]})
        elif fingerprint(previous) == fingerprint(entry):
            stamps = {k: previous[k] for k in STAMP_KEYS if k in previous}
            stamped.append({**entry, **stamps})
        else:
            stamped.append({**entry, "added": previous.get("added", 1), "changed": version,
                            "changes": previous.get("changes", []) + [version],
                            "was": previous_values(entry, previous)})
    return stamped


def removed_entries(new_entries, old_entries, prior_removed, version, list_name):
    """Keep a record of entries that disappeared, so a reader sees what was dropped."""
    new_ids = {entry["id"] for entry in new_entries}
    kept = [r for r in prior_removed if not (r["list"] == list_name and r["id"] in new_ids)]
    gone = [{"id": e["id"], "title": e.get("title") or e.get("label", ""),
             "list": list_name, "removed": version}
            for e in old_entries if e["id"] not in new_ids]
    return kept + gone


def is_text(value):
    """Text or a number: what the page can print. An object or a list there would break it."""
    return value is None or isinstance(value, (str, int, float))


def is_list_of(kind, value):
    return isinstance(value, list) and all(isinstance(one, kind) for one in value)


def broken_unicode(value, where):
    """Name every text that holds half a character (a lone surrogate): it cannot be written to a file."""
    if isinstance(value, str):
        return [f"{where}: broken Unicode (half a character)"] if re.search("[\ud800-\udfff]", value) else []
    if isinstance(value, list):
        return [error for index, one in enumerate(value) for error in broken_unicode(one, f"{where}[{index}]")]
    if isinstance(value, dict):
        return [error for key, one in value.items()
                for error in broken_unicode(key, where) or broken_unicode(one, f"{where}.{key}" if where else key)]
    return []


def shape_errors(report):
    """Check the outline first, so the other checks can read every field safely."""
    if not isinstance(report, dict):
        return ["the report must be a JSON object"]
    errors = [f"'{key}' must be text" for key in REPORT_TEXT if not is_text(report.get(key))]
    if report.get("asks") is not None and not is_list_of(str, report["asks"]):
        errors.append("'asks' must be a list of strings")
    else:
        errors.extend(f"asks[{index}] has {len(ask)} characters; at most {ASK_CHARS_MAX}"
                      for index, ask in enumerate(report.get("asks") or []) if len(ask) > ASK_CHARS_MAX)
    for name in STAMPED_LISTS:
        if not is_list_of(dict, report.get(name, [])):
            errors.append(f"'{name}' must be a list of objects")
            continue
        for index, entry in enumerate(report.get(name, [])):
            errors.extend(f"{name}[{index}] '{key}' must be text or a number" for key in ENTRY_TEXT if not is_text(entry.get(key)))
            shots = entry.get("shots")
            if shots is not None and not (is_list_of(dict, shots) and all(is_text(shot.get("label")) for shot in shots)):
                errors.append(f"{name}[{index}] 'shots' must be a list of objects with a text 'label'")
    return errors


def validate(report):
    """Fail early with every problem listed, so one run is enough to fix the data."""
    errors = shape_errors(report) + broken_unicode(report, "")
    if errors:
        raise ReportError("; ".join(errors))
    for key in ("id", "kind", "title", "summary"):
        if not report.get(key):
            errors.append(f"missing '{key}'")
    if report.get("kind") not in KINDS:
        errors.append(f"kind must be one of {KINDS}")
    for name in ("items", "sections"):
        seen = set()
        for index, entry in enumerate(report.get(name, [])):
            if not entry.get("id") or not entry.get("title"):
                errors.append(f"{name}[{index}] needs 'id' and 'title'")
            if entry.get("id") in seen:
                errors.append(f"{name}: duplicate id {entry.get('id')}")
            seen.add(entry.get("id"))
    for index, item in enumerate(report.get("items", [])):
        errors.extend(item_errors(index, item))
    for section in report.get("sections", []):
        if "chart" in section:
            errors.extend(chart_errors(section.get("id"), section["chart"]))
        if "why_map" in section:
            errors.extend(why_map_errors(section.get("id"), section["why_map"]))
    for index, stat in enumerate(report.get("stats", [])):
        if not stat.get("label"):
            errors.append(f"stats[{index}] needs 'label'")
    if report.get("agents") is not None:
        errors.extend(agents_errors(report["agents"]))
    errors.extend(f"{name}[{index}]: a chart belongs in a section" for name in ("items", "stats")
                  for index, entry in enumerate(report.get(name, [])) if entry.get("chart") is not None)
    if errors:
        raise ReportError("; ".join(errors))


def item_errors(index, item):
    """Check one item's vocabulary, so a typo cannot silently sort last or lose its colour."""
    errors = []
    if item.get("kind", "task") not in ITEM_KINDS:
        errors.append(f"items[{index}] kind must be one of {ITEM_KINDS}")
    priority = item.get("priority")
    if priority is not None and (isinstance(priority, bool) or not isinstance(priority, (int, float))):
        errors.append(f"items[{index}] priority must be a number")
    if item.get("impact") is not None and item["impact"] not in IMPACT_RANK:
        errors.append(f"items[{index}] impact must be one of {tuple(IMPACT_RANK)}")
    if item.get("status") is not None and item["status"] not in STATUSES:
        errors.append(f"items[{index}] status must be one of {STATUSES}")
    return errors


def chart_errors(section_id, chart):
    """Check a chart's shape here, because a malformed one renders as a blank page."""
    where = f"chart in section {section_id}"
    if not isinstance(chart, dict) or chart.get("type") not in CHART_TYPES:
        return [f"{where}: type must be one of {CHART_TYPES}"]
    labels, series = chart.get("labels"), chart.get("series")
    if not isinstance(labels, list) or not labels or not isinstance(series, list) or not series:
        return [f"{where}: needs non-empty 'labels' and 'series'"]
    errors = []
    named = [chart.get("title"), chart.get("unit"), *labels, *(one.get("name") for one in series if isinstance(one, dict))]
    if not all(map(is_text, named)):
        errors.append(f"{where}: title, unit, labels and series names must be text or numbers")
    if len(labels) * len(series) > CHART_POINTS_MAX:
        errors.append(f"{where}: at most {CHART_POINTS_MAX} points (labels x series); got {len(labels) * len(series)}")
    if len(series) > MAX_SERIES:
        errors.append(f"{where}: at most {MAX_SERIES} series, one per colour; got {len(series)}")
    for index, one in enumerate(series):
        values = one.get("values") if isinstance(one, dict) else None
        numeric = isinstance(values, list) and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < CHART_VALUE_MAX for v in values)
        if not numeric or len(values) != len(labels):
            errors.append(f"{where}: series[{index}] needs {len(labels)} numeric values")
    return errors


def why_map_errors(section_id, why_map):
    """Check a Why Map here: a missing reason defeats its purpose, and a broken link would draw a wrong map."""
    where = f"why_map in section {section_id}"
    if not isinstance(why_map, dict):
        return [f"{where}: must be an object"]
    lanes, nodes, edges = why_map.get("lanes"), why_map.get("nodes"), why_map.get("edges", [])
    if not (is_list_of(str, lanes) and is_list_of(dict, nodes) and is_list_of(dict, edges)):
        return [f"{where}: needs 'lanes' (texts), 'nodes' and 'edges' (objects)"]
    texts = [why_map.get("why"), *(node.get(key) for node in nodes for key in ("id", "title", "note", "why", "lane", "state")),
             *(edge.get(key) for edge in edges for key in ("from", "to", "label", "state"))]
    if not all(value is None or isinstance(value, str) for value in texts):
        return [f"{where}: every field of the map, its nodes and its edges must be text"]
    errors = [] if (why_map.get("why") or "").strip() else [f"{where}: missing 'why', the reason for the whole change"]
    for name, found, most in (("lanes", lanes, MAP_LANES_MAX), ("nodes", nodes, MAP_NODES_MAX), ("edges", edges, MAP_EDGES_MAX)):
        if len(found) > most:
            errors.append(f"{where}: at most {most} {name}; got {len(found)}")
    ids = [node.get("id") for node in nodes]
    if len(set(ids)) != len(ids) or len(set(lanes)) != len(lanes):
        errors.append(f"{where}: node ids and lanes must not repeat")
    for index, node in enumerate(nodes):
        state = node.get("state", "same")
        if not node.get("id") or not node.get("title"):
            errors.append(f"{where}: nodes[{index}] needs 'id' and 'title'")
        if node.get("lane") not in lanes:
            errors.append(f"{where}: nodes[{index}] lane must be one of 'lanes'")
        if state not in MAP_STATES:
            errors.append(f"{where}: nodes[{index}] state must be one of {MAP_STATES}")
        elif state != "same" and not (node.get("why") or "").strip():
            errors.append(f"{where}: nodes[{index}] is {state}, so it needs 'why'")
    errors.extend(f"{where}: lane {lane!r} has no node" for lane in lanes if lane not in [node.get("lane") for node in nodes])
    if all(node.get("state", "same") == "same" for node in nodes):
        errors.append(f"{where}: no node is added, changed or removed")
    pairs = [(edge.get("from"), edge.get("to")) for edge in edges]
    for index, (start, end) in enumerate(pairs):
        if start not in ids or end not in ids or start == end:
            errors.append(f"{where}: edges[{index}] must join two different nodes")
        if edges[index].get("state", "same") not in MAP_STATES:
            errors.append(f"{where}: edges[{index}] state must be one of {MAP_STATES}")
    if len(set(pairs)) != len(pairs):
        errors.append(f"{where}: two edges join the same nodes in the same direction; merge their labels")
    return errors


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


def lacks_why_map(report):
    """Tell whether a delivery reports finished tasks without showing what changed and why."""
    return (report["kind"] == "delivery" and any(item.get("kind", "task") == "task" and item.get("status") == "done" for item in report["items"])
            and not any(section.get("why_map") for section in report["sections"]))


def field_changes(prepared, previous, version):
    """Record which versions changed the summary and the asks: the parts read first."""
    changes = dict((previous or {}).get("field_changes", {}))
    for field in STAMPED_FIELDS:
        if previous and differs(prepared, previous, field):
            changes[field] = changes.get(field, []) + [version]
    return changes


def differs(new, old, field):
    """Compare one report field; a missing list and an empty one are the same."""
    return (new.get(field) or None) != (old.get(field) or None)


def close_wordings(removed, added):
    """Find similar old and new asks, best match first, and tell whether the work budget left some pairs out."""
    # shortcut: the budget keeps the worst case at a few seconds; raise it if real asks ever reach it
    budget, close, skipped = ASK_WORK_MAX, [], False
    for now in added:
        matcher = None
        for was in removed:
            size = len(was) + len(now)
            budget -= ASK_PAIR_WORK + size
            if budget < 0:
                return sorted(close, key=lambda pair: -pair[0]), True
            if 2 * min(len(was), len(now)) < REWORDED_RATIO * size:  # the lengths alone rule it out
                continue
            if len(was) * len(now) > budget:
                skipped = True
                continue
            matcher = matcher or difflib.SequenceMatcher(None, "", now, autojunk=False)  # built late: it copies the whole ask
            matcher.set_seq1(was)
            if matcher.quick_ratio() < REWORDED_RATIO:
                continue
            budget -= len(was) * len(now)
            if (ratio := matcher.ratio()) >= REWORDED_RATIO:
                close.append((ratio, was, now))
    return sorted(close, key=lambda pair: -pair[0]), skipped


def asks_diff(new, old):
    """Split changed asks into added, removed and reworded; the closest wordings are paired first."""
    added, removed, reworded = Counter(new) - Counter(old), Counter(old) - Counter(new), []
    close, skipped = close_wordings(list(removed.elements()), list(added.elements()))
    for _, was, now in close:
        if removed[was] and added[now]:
            removed[was] -= 1
            added[now] -= 1
            reworded.append([was, now])
    left = {"added": list(added.elements()), "removed": list(removed.elements()), "reworded": reworded}
    left["uncompared"] = skipped and bool(left["added"] and left["removed"])
    return {name: found for name, found in left.items() if found}


def field_was(prepared, previous):
    """Keep what the summary said, and how the asks differed, before each one's last change."""
    was = dict((previous or {}).get("field_was", {}))
    if previous and differs(prepared, previous, "summary"):
        was["summary"] = previous["summary"]
    if previous and differs(prepared, previous, "asks"):
        was["asks"] = asks_diff(prepared.get("asks") or [], [str(ask) for ask in previous.get("asks") or []])
    return was


def image_type(content):
    """Recognise a whole PNG or JPEG by its structure: the first bytes alone also fit a cut-off or made-up file."""
    if content.startswith(PNG_START):
        intact = zlib.crc32(content[12:29]) == int.from_bytes(content[29:33], "big") and PNG_END in content
        return "image/png" if intact else None
    at = 2 if content.startswith(b"\xff\xd8") else len(content)
    while at + 4 <= len(content) and content[at] == 0xFF:
        marker = content[at + 1]
        if marker in JPEG_FRAMES:
            return "image/jpeg" if content.find(b"\xff\xd9", at) > 0 else None
        at += 1 if marker == 0xFF else 2 + int.from_bytes(content[at + 2:at + 4], "big")
    return None


def data_uri(value, base_dir, where):
    """Inline a screenshot so the report is one self-contained file.

    Only a real PNG or JPEG inside the report's folder: a report is shared, so it must never carry another file along.
    """
    if not isinstance(value, str) or value.startswith("data:"):
        raise ReportError(f"{where}: must be the path of a PNG or JPEG file")
    try:
        path = (base_dir / value).resolve()
        if not path.is_relative_to(base_dir.resolve()):
            raise ReportError(f"{where}: {value} is outside the report's folder")
        info = path.stat()
        if not stat.S_ISREG(info.st_mode):
            raise ReportError(f"{where}: {value} is not a regular file")
        if info.st_size > SHOT_BYTES_MAX:
            raise ReportError(f"{where}: {value} is larger than {SHOT_BYTES_MAX // 1024 ** 2} MB")
        content = path.read_bytes()
    except (OSError, ValueError) as error:
        raise ReportError(f"{where}: screenshot not found: {value[:200]}") from error
    mime = image_type(content)
    if not mime:
        raise ReportError(f"{where}: {value} is not a complete PNG or JPEG image")
    return f"data:{mime};base64,{base64.b64encode(content).decode()}"


def embed_shots(sections, base_dir):
    """Replace screenshot paths with inline images, resolved against report.json's folder."""
    embedded = []
    for section in sections:
        shots = []
        for index, shot in enumerate(section.get("shots") or []):
            inlined = {side: data_uri(shot[side], base_dir, f"section {section['id']} shots[{index}] {side}")
                       for side in ("before", "after") if shot.get(side)}
            shots.append({**shot, **inlined})
        embedded.append({**section, "shots": shots} if shots else dict(section))
    return embedded


def providers_used(items):
    """Vendors, with their models, behind every owner and reviewer: who actually did the work."""
    vendor_of = {model: vendor for vendor, pairs in MODELS.items() for model, _ in pairs}
    used = {}
    for item in items:
        for name in (item.get("owner"), item.get("reviewer")):
            vendor, _, model = str(name or "").lower().partition("/")
            if not model and vendor in vendor_of:
                vendor, model = vendor_of[vendor], vendor
            if vendor:
                used.setdefault(vendor, set()).update({model} - {"", DEFAULT_MODEL})
    return ", ".join(vendor + (f" ({', '.join(sorted(models))})" if models else "")
                     for vendor, models in sorted(used.items()))


def sort_items(items):
    """Order by priority, then impact: the reader meets what matters most first."""
    return sorted(items, key=lambda item: (item.get("priority") is None, item.get("priority") or 0,
                                           IMPACT_RANK.get(item.get("impact"), 3)))


def latest_version(out_dir):
    """Find the newest stamped version already rendered in this folder."""
    numbers = [int(m.group(1)) for p in out_dir.glob("v*.json")
               if (m := re.fullmatch(r"v(\d+)\.json", p.name))]
    return max(numbers, default=0)


def build(report, previous, base_dir, today):
    """Produce the stamped data for the next version, or the same version if nothing changed."""
    validate(report)
    prepared = {**report,
                "items": sort_items(report.get("items", [])),
                "sections": embed_shots(report.get("sections", []), base_dir),
                "stats": [{**s, "id": s.get("id", s["label"])} for s in report.get("stats", [])]}
    same = set()
    if not prepared.get("asks"):  # no asks, null and an empty list all say the same, also in reports stored earlier
        same = {fingerprint({**prepared, "asks": empty}) for empty in (None, [])}
        prepared.pop("asks", None)
    source_hash = fingerprint(prepared)
    if previous and previous.get("source_hash") in same | {source_hash}:
        return previous
    version = (previous or {}).get("version", 0) + 1
    removed = (previous or {}).get("removed", [])
    for name in STAMPED_LISTS:
        old = [entry for entry in (previous or {}).get(name, []) if entry.get("label") != PROVIDERS_LABEL]
        removed = removed_entries(prepared[name], old, removed, version, name)
        prepared[name] = stamp_entries(prepared[name], old, version)
    history = (previous or {}).get("versions", []) + [{"version": version, "date": today}]
    return {**prepared, "providers": providers_used(prepared["items"]), "version": version, "date": report.get("date", today),
            "field_changes": field_changes(prepared, previous, version), "field_was": field_was(prepared, previous),
            "removed": removed, "versions": history, "source_hash": source_hash}


def render_html(data):
    """Fill the fixed template with the data as a JavaScript string that the page parses as JSON.

    Parsed JSON is plain data, and '<' is escaped so it can never close or comment out the script.
    """
    template = TEMPLATE.read_text(encoding="utf-8")
    if DATA_MARK not in template:
        raise ReportError(f"template {TEMPLATE} has no data marker")
    try:
        text = json.dumps(data, ensure_ascii=False, allow_nan=False)
    except ValueError as error:
        raise ReportError(f"the report holds a number that JSON cannot carry: {error}") from error
    payload = json.dumps(text, ensure_ascii=False)
    for char in "<\u2028\u2029":
        payload = payload.replace(char, f"\\u{ord(char):04x}")
    title = html.escape(f"{data['title']} v{data['version']}")
    head, _, tail = template.partition(DATA_MARK)  # split first, so a title that quotes the marker stays text
    return head.replace(TITLE_MARK, title) + payload + tail


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ReportError(f"cannot read {path}: {error}") from error


def refuse_symlink(path):
    if path.is_symlink():
        raise ReportError(f"{path} is a symbolic link; remove it, a version file must be a real file")


def write_whole(path, text):
    """Write a new file beside the target and swap it in: no half-written report, and no writing through a link."""
    temp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    try:
        with open(temp, "x", encoding="utf-8") as file:
            file.write(text)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def map_agents(folder):
    """Who did what, when the step that records it was skipped. A problem there must not stop the report."""
    root = folder.resolve().parent.parent
    session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if not session or not (root / "LEDGER.md").is_file():
        return None
    try:
        found = agent_map.measured(root, session)
        return None if agents_errors(found) or not any("tokens" in a for a in found["agents"]) else found
    except Exception as error:
        print(f"report.py: the agents could not be read: {error!r}", file=sys.stderr)
        return None


def render(report_path, out_dir=None):
    """Read report.json, write vN.json and vN.html, return their paths and the version."""
    report_path = Path(report_path)
    out_dir = Path(out_dir) if out_dir else report_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    report = read_json(report_path)
    agents_path = report_path.parent / AGENTS_FILE
    if isinstance(report, dict) and "agents" not in report and agents_path.is_file():
        report["agents"] = read_json(agents_path)
    last = latest_version(out_dir)
    if last:
        refuse_symlink(out_dir / f"v{last}.json")
    previous = read_json(out_dir / f"v{last}.json") if last else None
    data = build(report, previous, report_path.parent, datetime.date.today().isoformat())
    guessed = []
    if data is not previous and not data.get("agents"):  # the step that records them was skipped
        if found := map_agents(report_path.parent) or (previous or {}).get("agents"):
            data["agents"] = found
            guessed = [a["name"] for a in found["agents"] if not a.get("did")]
    json_path = out_dir / f"v{data['version']}.json"
    html_path = out_dir / f"v{data['version']}.html"
    for path in (json_path, html_path):
        refuse_symlink(path)
    page = render_html(data)
    write_whole(json_path, json.dumps(data, ensure_ascii=False, indent=1))
    write_whole(html_path, page)
    warnings = [NO_WHY_MAP] * lacks_why_map(data) + [NO_AGENTS] * (data["kind"] == "delivery" and not data.get("agents"))
    if guessed and data["kind"] == "delivery":
        warnings.append(f"agents read from this session, {len(guessed)} without a result: run agent_map.py on the report's folder, write their 'did' and render again")
    return {"version": data["version"], "unchanged": data is previous,
            "json": str(json_path), "html": str(html_path), **({"warning": " | ".join(warnings)} if warnings else {})}


def main(argv=None):
    """Command line entry: one subcommand, render."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    render_cmd = sub.add_parser("render", help="stamp versions and write vN.html")
    render_cmd.add_argument("report", help="path to report.json")
    render_cmd.add_argument("--out", help="output folder (default: next to report.json)")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(render(args.report, args.out)))
    except ReportError as error:
        print(f"report.py: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
