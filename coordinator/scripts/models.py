#!/usr/bin/env python3
"""Detect agent CLIs and run a written brief on another vendor's CLI, read-only by default."""

import argparse
import datetime
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from ledger_store import LedgerError, now, resolve_root

PLACEHOLDER = "Run `models.py detect` to fill this file."
CANDIDATES = ("claude", "codex", "gemini", "agy", "cursor-agent", "opencode", "aider")
DEFAULT_MODEL = "(default)"
# Only aliases confirmed by the CLI's --help, plus the Claude subagent tiers.
MODELS = {"claude": (("haiku", "small"), ("sonnet", "mid"), ("opus", "top"), ("fable", "top"))}
# gemini requires a value for -p; the brief on stdin is placed before it.
GEMINI_SUFFIX = "Follow the instructions above."
# agy in plan mode writes a plan file and waits unless told to answer, and it ends the run
# with no reply as soon as it tries a shell command.
AGY_READ_ONLY_PREFIX = ("Answer directly in your reply. Do not write a plan or any file. "
                        "Do not run shell commands, they end this run: use your file tools, "
                        "and say what you could not check.\n\n")
# Print mode cannot ask, so a writing run allows shell commands for that run only (never saved).
AGY_WRITE_SETTINGS = '{"permissions":{"allow":["command(*)"]}}'
PROBE_PROMPT = "Reply with the single word OK and nothing else."
PROBE_TIMEOUT = 120
RUN_TIMEOUT = 900
TIMEOUT_EXIT = 124
STOP_GRACE = 5
DEFAULT_NOTE = "vendor default model; add rows for specific models"


class Refused(Exception):
    """A request the script will not carry out; the message says why."""


def model_args(flag, model):
    """Omit the model flag when the CLI should pick its own default."""
    return [] if model in (None, DEFAULT_MODEL) else [flag, model]


def build_claude(model, write, cwd, out):
    """Claude Code print mode; the permission mode decides read-only or write."""
    mode = "acceptEdits" if write else "plan"
    argv = ["claude", "-p", "--output-format", "text", "--permission-mode", mode]
    return argv + model_args("--model", model), True


def build_codex(model, write, cwd, out):
    """Codex exec; the sandbox decides read-only or write, `-` reads stdin."""
    sandbox = "workspace-write" if write else "read-only"
    argv = ["codex", "exec", "-s", sandbox, "-C", cwd, "-o", out, "--skip-git-repo-check"]
    return argv + model_args("-m", model) + ["-"], True


def build_gemini(model, write, cwd, out):
    """Gemini headless mode; `plan` approval mode is its read-only mode."""
    mode = "auto_edit" if write else "plan"
    argv = ["gemini", "-p", GEMINI_SUFFIX, "-o", "text", "--approval-mode", mode]
    return argv + model_args("-m", model), True


def build_agy(model, write, cwd, out):
    """Antigravity print mode; `plan` is its read-only mode. `-p` takes the brief as its value."""
    mode = "accept-edits" if write else "plan"
    argv = ["agy", "--mode", mode, "--output-format", "text"]
    argv += ["--settings", AGY_WRITE_SETTINGS] if write else []
    return argv + model_args("--model", model) + ["-p"], False


def build_cursor(model, write, cwd, out):
    """Cursor print mode has all tools and no read-only switch; `--` guards the prompt."""
    argv = ["cursor-agent", "-p", "--output-format", "text"]
    return argv + model_args("--model", model) + ["--"], False


ADAPTERS = {
    "claude": {"build": build_claude, "read_only": True},
    "codex": {"build": build_codex, "read_only": True},
    "gemini": {"build": build_gemini, "read_only": True},
    "agy": {"build": build_agy, "read_only": True, "read_only_prefix": AGY_READ_ONLY_PREFIX},
    "cursor-agent": {"build": build_cursor, "read_only": False},
}


def cli_version(path):
    """First line of `--version`, so the user can see what was detected."""
    try:
        done = subprocess.run([path, "--version"], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return "version unknown"
    lines = done.stdout.strip().splitlines()
    return lines[0] if done.returncode == 0 and lines else "version unknown"


def detect(which=shutil.which, version=cli_version):
    """List (vendor, version) for every known CLI on PATH."""
    paths = ((name, which(name)) for name in CANDIDATES)
    return [(name, version(path)) for name, path in paths if path]


def rows(found):
    """Registry rows, one per model of each detected vendor."""
    result = []
    for vendor, _ in found:
        adapter = ADAPTERS.get(vendor)
        if vendor == "claude":
            through = "subagent"
        else:
            through = f"models.py run --vendor {vendor}" if adapter else "(no adapter)"
        read_only = "yes" if adapter and adapter["read_only"] else "no"
        for model, tier in MODELS.get(vendor, ((DEFAULT_MODEL, "mid"),)):
            notes = DEFAULT_NOTE if model == DEFAULT_MODEL else ""
            result.append({"vendor": vendor, "model": model, "tier": tier,
                           "run_through": through, "read_only": read_only,
                           "enabled": "yes" if adapter else "no", "notes": notes})
    return result


def row_line(cells):
    """One markdown table row; an empty cell stays a single space."""
    return "|" + "".join(f" {cell} |" if cell else " |" for cell in cells)


def registry(found, date):
    """Render MODELS.md, the file the coordinator reads and the user edits."""
    lines = ["# Models",
             f"Detected {date}. Edit freely: remove a row to forbid a model, change a tier, add notes.",
             "`models.py probe --write` sets Enabled from the CLIs that answer; "
             "the ledger refuses a row that says no.",
             "",
             "| Vendor | Model | Tier | Run through | Read-only | Enabled | Notes |",
             "|---|---|---|---|---|---|---|"]
    lines += [row_line(row.values()) for row in rows(found)]
    return "\n".join(lines + ["", "## Notes from past runs", ""])


def mark_enabled(text, answer):
    """Set Enabled on every registry row; `answer(vendor)` is True, False or None to leave it.

    A registry written before the column existed gets it added, with every row enabled.
    """
    out, header, is_registry, add = [], None, False, False
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            header = None
            out.append(line)
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if header is None:
            header = [cell.lower() for cell in cells]
            is_registry = "vendor" in header and "model" in header
            add = is_registry and "enabled" not in header
            if add:
                header.append("enabled")
                cells.append("Enabled")
        elif is_registry:
            divider = all(set(cell) <= set("-:") for cell in cells)
            if add:
                cells.append("---" if divider else "yes")
            cells += [""] * (len(header) - len(cells))
            verdict = None if divider else answer(cells[header.index("vendor")].lower())
            if verdict is not None:
                cells[header.index("enabled")] = "yes" if verdict else "no"
        out.append(row_line(cells) if is_registry else line)
    return "\n".join(out) + "\n" * text.endswith("\n")


def write_registry(path, text, force):
    """Write the registry without destroying a file the user has edited."""
    if path.exists() and not force and PLACEHOLDER not in path.read_text().splitlines():
        raise Refused(f"{path} has been edited; pass --force to overwrite it")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def run_process(argv, stdin, cwd, timeout, stdout, stderr):
    """Run a CLI in its own process group so a timeout also stops its children.

    agy starts its commands in other process groups and only stops them itself when it is
    asked to end, so the group gets SIGTERM and a short wait before SIGKILL.
    """
    pipe = subprocess.DEVNULL if stdin is None else subprocess.PIPE
    process = subprocess.Popen(argv, stdin=pipe, stdout=stdout, stderr=stderr,
                               cwd=cwd, start_new_session=True)
    try:
        process.communicate(stdin, timeout=timeout)
    except BaseException:
        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(STOP_GRACE)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            pass
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):  # macOS: only a zombie is left
            pass
        process.wait()
        raise
    code = process.returncode
    return code if code >= 0 else 128 - code


def git_dirs(cwd):
    """Return (git dir, common git dir) for `cwd`, or None outside a repository.

    Raises Refused when git cannot tell, so a write is never allowed by mistake.
    """
    env = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE")}
    done = subprocess.run(["git", "-C", cwd, "rev-parse", "--path-format=absolute",
                           "--git-dir", "--git-common-dir"],
                          capture_output=True, text=True, env={**env, "LC_ALL": "C"})
    if done.returncode == 0:
        git_dir, common_dir = done.stdout.splitlines()
        return git_dir, common_dir
    if "not a git repository" in done.stderr:
        return None
    raise Refused(f"git cannot inspect {cwd}: {' '.join(done.stderr.split())}")


def check_request(vendor, brief, model, allow_unsandboxed):
    """Reject a bad vendor, model or brief before anything is run or deleted."""
    if not ADAPTERS[vendor]["read_only"] and not allow_unsandboxed:
        raise Refused(f"{vendor} has no sandbox; pass --allow-unsandboxed")
    if model and model.startswith("-"):
        raise Refused(f"model name cannot start with '-': {model}")
    if not brief.is_file():
        raise Refused(f"brief not found: {brief}")


def check_cwd(cwd, writes, allow_main_checkout, git):
    """Resolve the working directory; a writing run must name one that is safe to change."""
    if writes and not cwd:
        raise Refused("--write and --review need an explicit --cwd")
    path = str(Path(cwd or ".").resolve())
    if not os.path.isdir(path):
        raise Refused(f"--cwd is not a directory: {path}")
    if writes and not allow_main_checkout:
        dirs = git(path)
        if dirs and dirs[0] == dirs[1]:
            raise Refused(f"{path} is a main checkout; use a worktree or --allow-main-checkout")
    return path


def output_path(brief, out, force):
    """Pick the output file; files the user named are only replaced with --force."""
    path = Path(out).resolve() if out else Path(f"{brief}.out.md")
    targets = (path, Path(f"{path}.err"))
    if brief in targets:
        raise Refused("--out would overwrite the brief")
    existing = [str(target) for target in targets if target.exists()]
    if out and existing and not force:
        raise Refused(f"{existing[0]} exists; pass --force to overwrite it")
    return path


def execute(argv, stdin, cwd, timeout, out, runner):
    """Run the CLI, keep its output in `out` and `out.err`, return (code, timed_out)."""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    timed_out = False
    with tempfile.TemporaryFile() as stdout, open(f"{out}.err", "wb") as stderr:
        try:
            code = runner(argv, stdin, cwd, timeout, stdout, stderr)
        except subprocess.TimeoutExpired:
            code, timed_out = TIMEOUT_EXIT, True
        except OSError as error:
            stderr.write(f"cannot run {argv[0]}: {error}\n".encode())
            code = 127
        # A CLI that writes `out` itself (codex -o) wins over its stdout.
        if not out.exists() or out.stat().st_size == 0:
            stdout.seek(0)
            out.write_bytes(stdout.read())
        # agy exits 0 with no reply when a tool it needs is blocked.
        if code == 0 and not out.read_bytes().strip():
            stderr.write(b"\nmodels.py: the CLI exited 0 without a reply\n")
            code = 1
    return code, timed_out


def run(vendor, brief, model=None, write=False, cwd=None, timeout=RUN_TIMEOUT, out=None,
        allow_unsandboxed=False, review=False, allow_main_checkout=False, force=False,
        runner=run_process, git=git_dirs):
    """Run a brief on one vendor and describe the outcome as a JSON-ready dict."""
    brief = Path(brief).resolve()
    writes = write or review
    check_request(vendor, brief, model, allow_unsandboxed)
    cwd = check_cwd(cwd, writes, allow_main_checkout, git)
    out = output_path(brief, out, force)
    argv, uses_stdin = ADAPTERS[vendor]["build"](model, writes, cwd, str(out))
    prompt = brief.read_bytes()
    if not uses_stdin:
        prefix = "" if writes else ADAPTERS[vendor].get("read_only_prefix", "")
        argv = argv + [prefix + prompt.decode(errors="replace")]
    started = time.monotonic()
    code, timed_out = execute(argv, prompt if uses_stdin else None, cwd, timeout, out, runner)
    # A vendor without a read-only mode can write, so never report it as read-only.
    mode = "write" if write or not ADAPTERS[vendor]["read_only"] else "read-only"
    return {"vendor": vendor, "model": model or DEFAULT_MODEL,
            "mode": "review" if review else mode, "exit_code": code,
            "seconds": round(time.monotonic() - started, 1), "output_file": str(out),
            "timed_out": timed_out}


def record_run(brief, result):
    """Add this run to the project's trace; a failed write must not lose the run's result."""
    try:
        root = resolve_root(argparse.Namespace(root=None, project=None))
        if not (root / "LEDGER.md").is_file():
            return
        line = {"ended": now(), "session": os.environ.get("CLAUDE_CODE_SESSION_ID", ""),
                "label": Path(brief).stem,
                **{k: result[k] for k in ("vendor", "model", "mode", "seconds", "exit_code",
                                          "timed_out")}}
        with open(root / "runs.jsonl", "a", encoding="utf-8") as handle:
            handle.write(json.dumps(line) + "\n")
    except (LedgerError, OSError) as error:
        print(f"models.py: run not traced: {error}", file=sys.stderr)


def probe_one(vendor, runner):
    """Send the fixed harmless prompt from an empty directory and summarise the reply."""
    with tempfile.TemporaryDirectory() as tmp:
        brief = Path(tmp, "brief.md")
        brief.write_text(PROBE_PROMPT)
        empty = Path(tmp, "empty")
        empty.mkdir()
        # Unsandboxed is acceptable here only: fixed prompt, empty directory.
        result = run(vendor, brief, cwd=empty, timeout=PROBE_TIMEOUT,
                     allow_unsandboxed=True, runner=runner)
        out = Path(result["output_file"])
        reply = out.read_text(errors="replace").strip()
        worked = result["exit_code"] == 0 and "OK" in reply.upper()
        if not worked:
            error = Path(f"{out}.err").read_text(errors="replace").strip()
            reply = "timed out. " * result["timed_out"] + (error or reply)
    shown = " ".join(reply.split())[:80].replace("|", "/")
    return worked, f"| {vendor} | {'yes' if worked else 'no'} | {result['seconds']} | {shown} |"


def probe_all(vendor, which=shutil.which, runner=run_process):
    """Ask each installed non-Claude CLI to answer; {vendor: (worked, table row)}."""
    names = [vendor] if vendor else [v for v in ADAPTERS if v != "claude"]
    return {name: probe_one(name, runner) for name in names if which(name)}


def probe(vendor, which=shutil.which, runner=run_process, write=None):
    """Check which non-Claude CLIs actually answer, for example whether they are logged in.

    With `write`, record the result in that MODELS.md: a vendor that did not answer, is not
    installed or has no adapter becomes Enabled no. Claude is the host and is left alone.
    """
    results = probe_all(vendor, which, runner)
    if write:
        if not write.is_file():
            raise Refused(f"{write} not found; run detect --write first")

        def answer(name):
            """None leaves a row untouched: Claude, or vendors outside a single-vendor probe."""
            if name == "claude" or (vendor and name != vendor):
                return None
            return name in results and results[name][0]

        write.write_text(mark_enabled(write.read_text(encoding="utf-8"), answer), encoding="utf-8")
    lines = ["| vendor | worked | seconds | output or error |", "|---|---|---|---|"]
    return "\n".join(lines + [row for _, row in results.values()])


def parse_args(argv):
    """Command line definition."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    found = commands.add_parser("detect", help="list installed CLIs as a model registry")
    found.add_argument("--json", action="store_true")
    found.add_argument("--write", type=Path, metavar="PATH")
    found.add_argument("--force", action="store_true")
    runs = commands.add_parser("run", help="run a brief on a vendor CLI")
    runs.add_argument("--vendor", required=True, choices=ADAPTERS)
    runs.add_argument("--brief", required=True)
    runs.add_argument("--model")
    modes = runs.add_mutually_exclusive_group()
    modes.add_argument("--write", action="store_true")
    modes.add_argument("--review", action="store_true",
                       help="write mode for tests and builds; use a disposable worktree")
    runs.add_argument("--cwd", help="required with --write or --review")
    runs.add_argument("--allow-main-checkout", action="store_true")
    runs.add_argument("--timeout", type=float, default=RUN_TIMEOUT)
    runs.add_argument("--out")
    runs.add_argument("--force", action="store_true", help="overwrite an existing --out")
    runs.add_argument("--allow-unsandboxed", action="store_true")
    probes = commands.add_parser("probe", help="check that each non-Claude CLI answers")
    probes.add_argument("--vendor", choices=ADAPTERS)
    probes.add_argument("--write", type=Path, metavar="MODELS.md",
                        help="mark each vendor enabled or disabled in this registry")
    return parser.parse_args(argv)


def detect_command(args):
    """Print or save the registry."""
    found = detect()
    text = registry(found, datetime.date.today().isoformat())
    if args.write:
        write_registry(args.write, text, args.force)
    if args.json:
        print(json.dumps({"versions": dict(found), "models": rows(found)}, indent=2))
    else:
        print(text)


def main(argv=None, runner=run_process, git=git_dirs):
    """Entry point; returns the process exit code."""
    args = vars(parse_args(argv))
    command = args.pop("command")
    try:
        if command == "detect":
            detect_command(argparse.Namespace(**args))
        elif command == "probe":
            print(probe(args["vendor"], runner=runner, write=args["write"]))
        else:
            result = run(runner=runner, git=git, **args)
            record_run(args["brief"], result)
            print(json.dumps(result))
            return result["exit_code"]
    except (Refused, OSError) as error:
        print(f"models.py: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
