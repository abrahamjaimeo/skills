"""Ledger files: frontmatter, ids, sections, the log, the lock and where the ledger lives."""

import contextlib
import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows has no fcntl; the ledger lock needs it.
    raise SystemExit("error: the coordinator ledger needs macOS, Linux or WSL")


KINDS = {"tasks": "T", "gaps": "G", "decisions": "D"}
DEFAULT_FOLDER = ".coordinator"
# An Obsidian vault is a folder of markdown, so `obsidian` and `folder` behave the same.
DESTINATIONS = ("repo", "folder", "obsidian")
NUMBER_KEYS = {"priority", "size", "rounds", "round", "councils", "autonomy", "council_min_agree",
               "council_min_margin", "max_sweep_rounds", "max_review_rounds", "council_voters",
               "rounds_on_model", "max_agent_steps", "max_agent_minutes", "max_fix_attempts",
               "max_coordinator_steps", "max_parallel_modules"}
LIST_KEYS = {"blocked_by", "raised_gaps", "options", "past_models", "passes", "fix_tasks"}


class LedgerError(Exception):
    """A refused operation; main() turns it into one stderr line and exit code 2."""


def git_output(*args):
    """Ask git about the cwd; None outside a repository or without git."""
    try:
        done = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def project_name(args):
    """One name per repository, so every worktree shares the same vault folder."""
    name = args.project
    if not name:
        common = git_output("rev-parse", "--path-format=absolute", "--git-common-dir")
        if common:
            path = Path(common)
            name = path.parent.name if path.name == ".git" else path.name.removesuffix(".git")
        else:
            name = Path.cwd().name
    if name in ("", ".", "..") or "/" in name or len(name.splitlines()) != 1:
        raise LedgerError(f"invalid project name: {name!r}")
    return name


def config_file():
    """The user's coordinator settings file."""
    return Path.home() / ".coordinator" / "config.json"


def read_config():
    """The user's settings; empty when there is no file."""
    config = config_file()
    if not config.is_file():
        return {}
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
    except ValueError as err:
        raise LedgerError(f"invalid JSON in {config}: {err}") from err
    if not isinstance(data, dict):
        raise LedgerError(f"{config} must hold a JSON object")
    return data


def save_config(data):
    """Write the user's settings file."""
    config_file().parent.mkdir(parents=True, exist_ok=True)
    config_file().write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def optimize_setting():
    """Whether this user wants improvement proposals after a run; they decide, so no default."""
    return {True: "on", False: "off"}.get(read_config().get("optimize"), "not set")


def write_config(destination, path):
    """Choose where ledgers go: inside each repository, or under one folder for all projects."""
    if destination not in DESTINATIONS:
        raise LedgerError(f"destination must be one of {', '.join(DESTINATIONS)}; the ledger is "
                          "markdown files, so Notion, databases and graph stores are not "
                          "destinations")
    data = {**read_config(), "destination": destination}
    data.pop("path", None)
    if destination != "repo":
        folder = Path(path or "").expanduser().resolve()
        if not path or not folder.is_dir():
            raise LedgerError(f"--destination {destination} needs --path to an existing folder")
        data["path"] = str(folder)
    save_config(data)


def configured_vault():
    """The shared folder from the environment, else from the user's coordinator config."""
    if os.environ.get("COORDINATOR_VAULT"):
        return os.environ["COORDINATOR_VAULT"]
    data = read_config()
    return data.get("path") if data.get("destination", "repo") != "repo" else None


def resolve_root(args):
    """Decide which ledger a command works on: flag, env, vault, then the repository."""
    explicit = args.root or os.environ.get("COORDINATOR_LEDGER")
    if explicit:
        return Path(explicit).expanduser().resolve()
    vault = configured_vault()
    if vault:
        return Path(vault).expanduser().resolve() / "coordinator" / project_name(args)
    top = git_output("rev-parse", "--show-toplevel")
    return Path(top or Path.cwd()).resolve() / DEFAULT_FOLDER


def now():
    """UTC timestamp to the minute, the ledger's only time format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def one_line(value):
    """Refuse multi-line scalars, which would corrupt frontmatter."""
    text = str(value).strip()
    if len(text.splitlines()) > 1:
        raise LedgerError(f"value must be a single line: {text!r}")
    return text


def dump_item(value):
    """Quote a list item only when its text would break the [a, b] form."""
    text = one_line(value)
    return json.dumps(text) if not text or any(c in text for c in ',[]"') else text


def dump_doc(meta, body):
    """Serialize frontmatter in its existing key order, followed by the body."""
    lines = []
    for key, value in meta.items():
        if isinstance(value, list):
            text = "[" + ", ".join(dump_item(v) for v in value) + "]"
        else:
            text = one_line(value)
        lines.append(f"{key}: {text}".rstrip())
    return "---\n" + "\n".join(lines) + "\n---\n" + body


def parse_value(key, text):
    """Type a value by its key, so a title like "42" or "[x]" stays a string."""
    if key in LIST_KEYS:
        items = re.findall(r'\s*("(?:\\.|[^"\\])*"|[^,]+)', text[1:-1])
        return [json.loads(i) if i.startswith('"') else i.strip() for i in items]
    if key in NUMBER_KEYS and re.fullmatch(r"-?\d+(\.\d+)?", text):
        return float(text) if "." in text else int(text)
    return text


def read_doc(path):
    """Split a ledger file into (frontmatter dict, body)."""
    text = path.read_text(encoding="utf-8")
    head, sep, body = text.partition("\n---\n")
    if not text.startswith("---\n") or not sep:
        raise LedgerError(f"no frontmatter in {path}")
    meta = {}
    for line in head.split("\n")[1:]:
        key, colon, value = line.partition(":")
        if colon:
            meta[key.strip()] = parse_value(key.strip(), value.strip())
    return meta, body


def write_atomic(path, text):
    """Replace a file in one step so an interrupted run cannot truncate it."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def append_log(root, message, manager_note=None):
    """Add one event to the append-only LEDGER.md; manager actions are marked for audit."""
    prefix = "-" if manager_note is None else "MANAGER:"
    if manager_note is not None:
        message = f"{message} [manager said: {manager_note}]"
    with open(root / "LEDGER.md", "a", encoding="utf-8") as handle:
        handle.write(f"{prefix} {now()} {' '.join(message.split())}\n")


def save(root, path, meta, body, event, manager_note=None):
    """Write a changed item, stamp it and record the event."""
    write_atomic(path, dump_doc({**meta, "updated": now()}, body))
    append_log(root, event, manager_note)


def add_review(root, **fields):
    """Keep every verdict as data, to measure later which reviews find problems."""
    with open(root / "reviews.jsonl", "a", encoding="utf-8") as handle:
        handle.write(json.dumps({"at": now(), **fields}) + "\n")


def read_reviews(root):
    """All recorded verdicts, oldest first."""
    path = root / "reviews.jsonl"
    if not path.is_file():
        return []
    try:
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    except ValueError as err:
        raise LedgerError(f"invalid JSON in {path}: {err}") from err


def kind_of(item_id):
    """Map an id to its folder, refusing anything that is not an id."""
    match = re.fullmatch(r"([TGD])-\d{3,}", item_id)
    if not match:
        raise LedgerError(f"invalid id: {item_id!r}")
    return next(k for k, prefix in KINDS.items() if prefix == match.group(1))


def load(root, item_id, only=None):
    """Find one item by id; `only` restricts commands that apply to a single kind."""
    kind = kind_of(item_id)
    if only and kind != only:
        raise LedgerError(f"{item_id} is not one of the {only}")
    for path in (root / kind).glob(f"{item_id}*.md"):
        if re.match(rf"{item_id}[-.]", path.name):
            return (path, *read_doc(path))
    raise LedgerError(f"unknown id: {item_id}")


def all_items(root, kind):
    """Every item of a kind in id order, tagged with kind and file for listing."""
    paths = (root / kind).glob(f"{KINDS[kind]}-*.md")
    items = [{**read_doc(p)[0], "kind": kind, "file": str(p)} for p in paths]
    return sorted(items, key=lambda m: int(m["id"].split("-")[1]))


def create(root, kind, title, fields, body):
    """Allocate the next id of a kind and write the new item."""
    title = one_line(title)
    if not title:
        raise LedgerError("title must not be empty")
    numbers = [int(m.group(1)) for p in (root / kind).glob("*.md")
               if (m := re.match(rf"{KINDS[kind]}-(\d+)", p.name))]
    item_id = f"{KINDS[kind]}-{max(numbers, default=0) + 1:03d}"
    slug = re.sub(r"[\W_]+", "-", title.lower()).strip("-")[:40].rstrip("-")
    path = root / kind / (f"{item_id}-{slug}.md" if slug else f"{item_id}.md")
    stamp = now()
    meta = {"id": item_id, "title": title, **fields, "created": stamp}
    save(root, path, meta, body, f"{item_id} added: {title}")
    return item_id


def quote_headings(text):
    """Escape '#' lines so free text can never forge or end a ledger section."""
    return "\n".join("\\" + ln if ln.lstrip().startswith("#") else ln
                     for ln in text.strip().splitlines())


def section_bounds(lines, name):
    """Locate a '## name' section as (heading index, end index), or None."""
    heading = f"## {name}"
    if heading not in lines:
        return None
    start = lines.index(heading)
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")),
               len(lines))
    return start, end


def section_text(body, name):
    """Contents of a section, used to prove evidence exists."""
    lines = body.split("\n")
    bounds = section_bounds(lines, name)
    return "\n".join(lines[bounds[0] + 1:bounds[1]]).strip() if bounds else ""


def append_section(body, name, block):
    """Return a new body with block added at the end of a section."""
    lines = body.split("\n")
    if not section_bounds(lines, name):
        lines = [*body.rstrip("\n").split("\n"), "", f"## {name}", ""]
    start, end = section_bounds(lines, name)
    old = "\n".join(lines[start + 1:end]).strip("\n")
    content = f"{old}\n{block}" if old else block
    return "\n".join([*lines[:start + 1], "", content, "", *lines[end:]])


def set_section(body, name, text):
    """Return a new body where a section holds only this text."""
    lines = body.split("\n")
    bounds = section_bounds(lines, name)
    if bounds:
        body = "\n".join([*lines[:bounds[0] + 1], "", *lines[bounds[1]:]])
    return append_section(body, name, text)


def new_body(**sections):
    """Body skeleton with the given section headings and initial text."""
    return "".join(f"\n## {name.replace('_', ' ')}\n\n" + (f"{text}\n" if text else "")
                   for name, text in sections.items())


@contextlib.contextmanager
def locked(root):
    """Serialize concurrent agents (ids, read-modify-write) by locking the ledger folder."""
    handle = os.open(root, os.O_RDONLY)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        os.close(handle)
