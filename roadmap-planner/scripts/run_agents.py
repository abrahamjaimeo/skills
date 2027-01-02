"""Who made a roadmap: read from this session's Claude Code transcripts, for the page behind the Agents button.

Only numbers, names and times are kept, never what an agent read or wrote. A session can also do other work, so only
the stretches spent on this roadmap count: from the request that led to it until the next request after a render.
Without a transcript (another tool, or a session that is gone) nothing is returned, and the page says so.
"""
import datetime
import json
import os
import re
from pathlib import Path

SKILL = "roadmap-planner"
MINE = "roadmap.json"
KIND_WORDS = (("review", r"review|\brevis"), ("vote", r"council|\bvote"), ("scout", r"explor|scout|\bread\b|investigat|research|\bfind\b|\blook|busca|\blee"))


def read_rows(path):
    """Dated lines of a transcript; a line still being written is skipped."""
    rows = []
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                row = json.loads(line)
                when = datetime.datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00"))
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            if isinstance(row.get("message"), dict) and when.tzinfo:
                rows.append({**row, "when": when})
    return rows


def blocks_of(row, kind):
    content = row["message"].get("content")
    return [b for b in content if isinstance(b, dict) and b.get("type") == kind] if isinstance(content, list) else []


def prompt_of(row):
    """The text of a request, or "" for a tool result or a note of the program itself."""
    if row.get("type") != "user" or row.get("isMeta") or row.get("isCompactSummary") or blocks_of(row, "tool_result"):
        return ""
    content = row["message"].get("content")
    text = content if isinstance(content, str) else " ".join(str(b.get("text", "")) for b in blocks_of(row, "text"))
    return "" if text.lstrip().startswith(("<task-notification", "<local-command", "<system-reminder")) else text


WORD = r"(\"[^\"\n]*\"|'[^'\n]*'|[^\s;&|()<>]+)"
STEP = re.compile(rf"(?:^|[;&|(]|\bexport\s)\s*(?P<name>\w+)={WORD}|(?:^|[;&|(])\s*cd\s+{WORD}"
                  rf"|(?:roadmap\.py|\$\{{?RP\}}?)['\"]?\s+(?P<run>render|check)\b(?P<rest>[^\n;&|]*)|>\s*{WORD}", re.MULTILINE)
HEREDOC = re.compile(r"(<<-?\s*['\"]?(\w+)['\"]?[^\n]*\n).*?^\s*\2$", re.DOTALL | re.MULTILINE)


def folder_of(path):
    """Folder of a roadmap.json, or "?" when its path is not plain or the folder is gone, as when it was moved."""
    return os.path.realpath(path.parent) if "$" not in str(path) and path.is_file() else "?"


def touched(block, cwd):
    """[(folder of each roadmap a tool call wrote, checked or rendered, or "?"; was it a render)], in the order it ran."""
    given = block.get("input") if isinstance(block.get("input"), dict) else {}
    if block.get("name") in ("Write", "Edit", "MultiEdit"):
        path = Path(str(given.get("file_path", "")))
        return [(folder_of(path), False)] if path.name == MINE else []
    command = str(given.get("command", "")) if block.get("name") == "Bash" else ""
    hits, base, values = [], Path(cwd or "."), {}

    def plain(word):
        text = re.sub(r"\$\{?(\w+)\}?", lambda m: values.get(m[1], m[0]), word.strip("\"'"))
        return os.path.expanduser(text)

    for step in STEP.finditer(HEREDOC.sub(r"\1", command)):  # what a script inside the command says is not a command
        _, value, moved, _, _, written = step.groups()
        if step["name"]:
            values[step["name"]] = plain(value)
        elif moved:
            base = base / plain(moved)
        elif step["run"]:
            named = next((w for w in map(plain, re.findall(WORD, step["rest"])) if w.endswith(MINE)), None)
            hits.append((folder_of(base / named) if named else "?", step["run"] == "render"))
        elif plain(written).endswith(MINE):
            hits.append((folder_of(base / plain(written)), False))
    return hits


def stretches(rows, folder, now=None):
    """The (start, end) times in which this conversation worked on the roadmap in `folder`."""
    found, prompt, opened, owner, state, rendered = [], None, None, None, "idle", False
    within = False  # the roadmap was touched in the middle of another skill's work, which goes on after the last touch

    def close(at):
        nonlocal opened
        at = min(at, last) if within and state == "on" else at
        if opened and owner == folder and at >= opened:
            found.append((opened, at))
        opened = None

    def touch(target, render, at):
        nonlocal opened, owner, state, rendered, within
        if target == "?":
            if state != "on":
                return
            target = owner
        if state == "on" and target != owner:
            start = max(prompt or last, last)
            close(start)
            opened = start
        elif state == "other":
            within = True
            opened = prompt if prompt and prompt > other else at
        elif state == "idle":
            opened = prompt or at
        owner, state, rendered = target, "on", rendered and state == "on" or render

    last = other = rows[0]["when"] if rows else now
    for row in rows:
        at = row["when"]
        text = prompt_of(row)
        skills = re.findall(r"<command-name>/?([\w:-]+)", text)
        if text:
            if state == "on" and rendered:  # the request after a render may be about something else
                close(at)
                owner, state, rendered, within = None, "other" if within else "idle", False, False
            prompt = at
        calls = blocks_of(row, "tool_use") if row.get("type") == "assistant" else []
        skills += [str((b.get("input") or {}).get("skill", "")) for b in calls if b.get("name") == "Skill"]
        for name in skills:
            if name.split(":")[-1] == SKILL:
                if state != "planning":
                    start = prompt or at
                    if state == "on":
                        start = max(start, last)
                        close(start)
                    opened, owner, state, rendered, within = start, None, "planning", False, False
            elif name.split(":")[-1] == "coordinator" or state != "planning":  # the work that follows is that skill's
                close(at)
                opened, owner, state, rendered, within, other = None, None, "other", False, False, at
        for block in calls:
            for hit in touched(block, row.get("cwd")):
                touch(*hit, at)
                last = at
    if now:  # the render that is running now may not be in the transcript yet
        touch(folder, True, now)
        last = now
    close(now or (rows[-1]["when"] if rows else datetime.datetime.now(datetime.timezone.utc)))
    return found


def measure(rows, spans=None):
    """Model, tokens and working minutes of a conversation, without the time it waited for a request."""
    usage, model, seconds, before = {}, "", 0, None
    for row in rows:
        if spans is not None and not any(a <= row["when"] <= b for a, b in spans):
            before = None
            continue
        if before and not prompt_of(row):
            seconds += max(0, (row["when"] - before).total_seconds())
        before = row["when"]
        message = row["message"]
        if row.get("type") == "assistant" and isinstance(message.get("usage"), dict):
            usage[message.get("id")] = message["usage"]  # one reply takes several lines; the last has the totals
            if message.get("model") != "<synthetic>":
                model = message.get("model") or model
    if not usage:
        return None
    keys = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
    return {"vendor": "claude", "model": model, "tokens": sum(u.get(k) or 0 for u in usage.values() for k in keys),
            "minutes": round(seconds / 60, 1)}


def transcripts(session):
    """The conversation and its subagents as (main file, [(id, meta, rows)]); None when there is none to read."""
    if not re.fullmatch(r"[\w-]+", session or ""):
        return None
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    main = next(iter(sorted(home.glob(f"*/{session}.jsonl"))), None)
    if main is None:
        return None
    team = []
    for path in sorted(home.glob(f"*/{session}/subagents/agent-*.jsonl")):
        try:
            meta = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        team.append((path.stem.removeprefix("agent-"), meta if isinstance(meta, dict) else {}, read_rows(path)))
    return read_rows(main), team


def kind_of(name, agent_type):
    if agent_type == "Explore":
        return "scout"
    return next((kind for kind, words in KIND_WORDS if re.search(words, name, re.IGNORECASE)), "other")


def record(folder, session, now=None):
    """The agents that made the roadmap in `folder`, planner first, or None when nothing shows who did."""
    found = transcripts(session)
    if not found:
        return None
    folder = os.path.realpath(folder)
    main, team = found
    planner, rows, spans = f"main-{session[:8]}", main, stretches(main, folder)
    if not spans:  # an agent of this session may be the one that plans
        planner, rows, spans = next(((ident, own, s) for ident, _, own in team if (s := stretches(own, folder))), (planner, main, []))
    if now and (spans or planner.startswith("main-")):
        spans = stretches(rows, folder, now)
    numbers = measure(rows, spans)
    if not numbers:
        return None
    agents = [{"id": planner, "name": "Roadmap Planner", "kind": "coordinator", **numbers}]
    launched = {b.get("id") for row in rows if any(a <= row["when"] <= b for a, b in spans) for b in blocks_of(row, "tool_use")}
    ids, waiting, added = {planner}, [one for one in team if one[0] != planner], True
    while added:  # an agent belongs to this roadmap when the planner, or an agent below it, started it meanwhile
        added = False
        for one in list(waiting):
            ident, meta, own = one
            above = meta.get("parentAgentId")
            if meta.get("toolUseId") in launched or above in ids - {planner}:
                waiting.remove(one)
                ids.add(ident)
                added = True
                name = str(meta.get("description") or ident)
                done = meta.get("finished", bool(own) and own[-1].get("type") == "assistant" and not blocks_of(own[-1], "tool_use"))
                agents.append({"id": ident, "name": name, "kind": kind_of(name, meta.get("agentType")), **(measure(own) or {"vendor": "claude"}),
                               "parent": above if above in ids else planner, "at": own[0]["when"].isoformat() if own else "", **({} if done else {"state": "unfinished"})})
    agents[1:] = sorted(agents[1:], key=lambda a: a["at"])
    return [{k: v for k, v in a.items() if k != "at" and v not in ("", None)} for a in agents]


def combine(recorded, written, earlier):
    """One list from what was measured, what the planner wrote, and the sessions that made earlier versions.

    Written entries add words and links to the measured agent of the same id or name; the numbers stay as measured.
    """
    written = written or {}
    now = [dict(a) for a in recorded or []]
    known = {a["id"] for a in now}
    old = [dict(a) for a in (earlier or {}).get("agents", []) if a["id"] not in known]
    alias, extra, free = {}, [], [*now, *old]
    for mine in written.get("agents", []):
        boss = mine["kind"] == "coordinator" and not mine.get("module") and not mine.get("parent")
        same = [a for a in free if a["id"] == mine["id"]] or [a for a in free if a["name"].casefold() == mine["name"].casefold()]
        twin = next(iter(same or (free[:1] if boss and recorded and free[:1] == now[:1] else [])), None)
        if twin:
            free = [a for a in free if a is not twin]
            alias[mine["id"]] = twin["id"]
            twin.update({k: v for k, v in mine.items() if k not in ("id", "tokens", "minutes", "vendor", "model") and not (boss and k == "name")})
        else:
            extra.append(dict(mine))
    agents = [*now, *extra, *old]
    if not agents:
        return None
    ids = {a["id"] for a in agents}
    for one in agents:
        one["from"] = [i for i in (alias.get(i, i) for i in one.get("from", [])) if i in ids]
        one["parent"] = alias.get(one.get("parent"), one.get("parent"))
        if one["parent"] not in ids:  # whoever planned this version started what nobody else is known to have started
            one["parent"] = now[0]["id"] if now and one in extra and one["kind"] != "coordinator" else None
    agents = [{k: v for k, v in a.items() if v not in (None, [])} for a in agents]
    tasks = {t["id"]: t for t in [*(earlier or {}).get("tasks", []), *written.get("tasks", [])]}
    summary = written.get("summary") or (earlier or {}).get("summary")
    return {**({"summary": summary} if summary else {}), "agents": agents, **({"tasks": list(tasks.values())} if tasks else {})}
