"""Tests for models.py. No real CLI is ever called: runner and `which` are faked."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import models

BYPASS = ("bypass", "yolo", "danger", "--force", "--dangerously", "--approve-for-me", "--trust")


def fake_runner(output=b"OK\n", code=0, calls=None):
    """Stand in for the subprocess runner and record what it was asked to run."""
    def runner(argv, stdin, cwd, timeout, stdout, stderr):
        if calls is not None:
            calls.append({"argv": argv, "stdin": stdin, "cwd": cwd, "timeout": timeout})
        stdout.write(output)
        stderr.write(b"progress\n")
        return code
    return runner


class BuildTest(unittest.TestCase):
    """Exact argv per vendor and mode."""

    def check(self, vendor, write, expected, uses_stdin=True, model="m1"):
        argv, stdin = models.ADAPTERS[vendor]["build"](model, write, "/w", "/o")
        self.assertEqual(argv, expected)
        self.assertEqual(stdin, uses_stdin)
        for arg in argv:
            self.assertFalse(any(bad in arg for bad in BYPASS if arg != "--skip-git-repo-check"), arg)
        self.assertNotIn("-y", argv)
        self.assertNotIn("-f", argv)

    def test_claude(self):
        for write, mode in ((False, "plan"), (True, "acceptEdits")):
            self.check("claude", write, ["claude", "-p", "--output-format", "text",
                                         "--permission-mode", mode, "--model", "m1"])

    def test_codex(self):
        for write, sandbox in ((False, "read-only"), (True, "workspace-write")):
            self.check("codex", write, ["codex", "exec", "-s", sandbox, "-C", "/w", "-o", "/o",
                                        "--skip-git-repo-check", "-m", "m1", "-"])

    def test_gemini(self):
        for write, mode in ((False, "plan"), (True, "auto_edit")):
            self.check("gemini", write, ["gemini", "-p", models.GEMINI_SUFFIX, "-o", "text",
                                         "--approval-mode", mode, "-m", "m1"])

    def test_agy(self):
        for write, mode in ((False, "plan"), (True, "accept-edits")):
            allow = ["--settings", models.AGY_WRITE_SETTINGS] if write else []
            self.check("agy", write, ["agy", "--mode", mode, "--output-format", "text", *allow,
                                      "--model", "m1", "-p"], uses_stdin=False)

    def test_cursor(self):
        for write in (False, True):
            self.check("cursor-agent", write, ["cursor-agent", "-p", "--output-format", "text",
                                               "--model", "m1", "--"], uses_stdin=False)

    def test_default_model_omits_flag(self):
        for vendor in models.ADAPTERS:
            for model in (None, "(default)"):
                argv, _ = models.ADAPTERS[vendor]["build"](model, False, "/w", "/o")
                self.assertNotIn("-m", argv)
                self.assertNotIn("--model", argv)


class DetectTest(unittest.TestCase):
    """Detection and the registry file."""

    def found(self):
        which = lambda name: f"/bin/{name}" if name in ("claude", "codex", "aider") else None
        return models.detect(which, lambda path: "1.0")

    def test_only_detected_vendors(self):
        found = self.found()
        self.assertEqual([v for v, _ in found], ["claude", "codex", "aider"])
        text = models.registry(found, "2026-12-24")
        self.assertIn("| claude | opus | top | subagent | yes | yes | |", text)
        note = "vendor default model; add rows for specific models"
        self.assertIn(f"| codex | (default) | mid | models.py run --vendor codex | yes | yes | {note} |", text)
        self.assertIn(f"| aider | (default) | mid | (no adapter) | no | no | {note} |", text)
        self.assertNotIn("| gemini |", text)

    def test_write_refuses_edited_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "MODELS.md")
            path.write_text("# Models\nmy notes\n")
            with self.assertRaises(models.Refused):
                models.write_registry(path, "new", force=False)
            self.assertEqual(path.read_text(), "# Models\nmy notes\n")
            models.write_registry(path, "new", force=True)
            self.assertEqual(path.read_text(), "new")

    def test_write_replaces_placeholder(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "MODELS.md")
            path.write_text(f"# Models\n{models.PLACEHOLDER}\n")
            models.write_registry(path, "new", force=False)
            self.assertEqual(path.read_text(), "new")


class RunTest(unittest.TestCase):
    """Running a brief through a fake runner."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.brief = self.tmp / "task.md"
        self.brief.write_text("--help me")
        env = mock.patch.dict(os.environ, {"COORDINATOR_LEDGER": str(self.tmp / "ledger")})
        env.start()
        self.addCleanup(env.stop)

    def test_a_run_is_traced_only_when_there_is_a_ledger(self):
        argv = ["run", "--vendor", "codex", "--brief", str(self.brief)]
        with contextlib.redirect_stdout(io.StringIO()):
            models.main(argv, runner=fake_runner())
            self.assertFalse((self.tmp / "ledger").exists())
            (self.tmp / "ledger").mkdir()
            (self.tmp / "ledger/LEDGER.md").write_text("# Ledger\n")
            models.main(argv, runner=fake_runner())
        (row,) = map(json.loads, (self.tmp / "ledger/runs.jsonl").read_text().splitlines())
        self.assertEqual((row["label"], row["vendor"], row["exit_code"]), ("task", "codex", 0))

    def test_writes_output_and_result(self):
        calls = []
        result = models.run("codex", self.brief, runner=fake_runner(calls=calls))
        out = self.tmp / "task.md.out.md"
        self.assertEqual(out.read_text(), "OK\n")
        self.assertEqual(Path(f"{out}.err").read_text(), "progress\n")
        self.assertEqual(calls[0]["stdin"], b"--help me")
        self.assertEqual(result["output_file"], str(out))
        self.assertEqual((result["mode"], result["model"], result["exit_code"], result["timed_out"]),
                         ("read-only", "(default)", 0, False))

    def test_cli_written_out_file_wins_and_stale_one_is_removed(self):
        out = self.tmp / "o.md"
        out.write_text("stale")
        def runner(argv, stdin, cwd, timeout, stdout, stderr):
            self.assertFalse(out.exists())
            out.write_text("last message")
            stdout.write(b"noise")
            return 0
        models.run("codex", self.brief, out=out, force=True, runner=runner)
        self.assertEqual(out.read_text(), "last message")

    def test_argument_prompt_follows_separator(self):
        calls = []
        models.run("cursor-agent", self.brief, allow_unsandboxed=True,
                   runner=fake_runner(calls=calls))
        self.assertEqual(calls[0]["argv"][-2:], ["--", "--help me"])
        self.assertIsNone(calls[0]["stdin"])

    def test_timeout_returns_124(self):
        def runner(argv, stdin, cwd, timeout, stdout, stderr):
            stdout.write(b"partial")
            raise subprocess.TimeoutExpired(argv, timeout)
        result = models.run("claude", self.brief, runner=runner)
        self.assertEqual((result["exit_code"], result["timed_out"]), (124, True))
        self.assertEqual(Path(result["output_file"]).read_text(), "partial")

    def test_empty_reply_is_a_failed_run(self):
        result = models.run("agy", self.brief, runner=fake_runner(output=b"\n"))
        self.assertEqual(result["exit_code"], 1)
        self.assertIn("without a reply", Path(f"{result['output_file']}.err").read_text())

    def test_timeout_lets_the_cli_stop_commands_in_other_groups(self):
        """The child runs in its own session, as agy's commands do."""
        late = self.brief.parent / "late"
        script = ("import signal, subprocess, sys\n"
                  "child = subprocess.Popen(['sh', '-c', 'sleep 3; touch \"$0\"', sys.argv[1]],"
                  " start_new_session=True)\n"
                  "signal.signal(signal.SIGTERM, lambda *_: (child.kill(), sys.exit(1)))\n"
                  "child.wait()\n")
        with self.assertRaises(subprocess.TimeoutExpired):
            models.run_process([sys.executable, "-c", script, str(late)], None, None, 1,
                               subprocess.DEVNULL, subprocess.DEVNULL)
        time.sleep(3)
        self.assertFalse(late.exists())

    def test_timeout_kills_a_cli_that_ignores_sigterm(self):
        script = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)"
        started = time.monotonic()
        with mock.patch.object(models, "STOP_GRACE", 0.5), \
                self.assertRaises(subprocess.TimeoutExpired):
            models.run_process([sys.executable, "-c", script], None, None, 1,
                               subprocess.DEVNULL, subprocess.DEVNULL)
        self.assertLess(time.monotonic() - started, 20)

    def test_no_read_only_vendor_refused(self):
        calls = []
        with self.assertRaises(models.Refused):
            models.run("cursor-agent", self.brief, runner=fake_runner(calls=calls))
        self.assertEqual(calls, [])
        result = models.run("cursor-agent", self.brief, allow_unsandboxed=True,
                            runner=fake_runner(calls=calls))
        self.assertEqual(result["mode"], "write")

    def test_agy_gets_the_brief_as_argument_with_a_read_only_prefix(self):
        for write, prefix in ((False, models.AGY_READ_ONLY_PREFIX), (True, "")):
            calls = []
            models.run("agy", self.brief, write=write, cwd=self.brief.parent,
                       allow_main_checkout=True, runner=fake_runner(calls=calls))
            self.assertIsNone(calls[0]["stdin"])
            self.assertEqual(calls[0]["argv"][-2:], ["-p", prefix + "--help me"])

    def test_rejects_flag_as_model_and_brief_as_out(self):
        for kwargs in ({"model": "--yolo"}, {"out": self.brief}):
            with self.assertRaises(models.Refused):
                models.run("gemini", self.brief, runner=fake_runner(), **kwargs)
        self.assertEqual(self.brief.read_text(), "--help me")

    def test_main_prints_json_and_mirrors_exit_code(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = models.main(["run", "--vendor", "gemini", "--brief", str(self.brief)],
                               runner=fake_runner(code=3))
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(buffer.getvalue())["exit_code"], 3)

    def test_probe_write_disables_vendors_that_do_not_answer(self):
        found = [("claude", "1"), ("codex", "1"), ("gemini", "1"), ("aider", "1")]
        which = lambda name: f"/bin/{name}" if name in ("codex", "gemini") else None

        def runner(argv, stdin, cwd, timeout, stdout, stderr):
            stdout.write(b"OK\n" if argv[0] == "codex" else b"not logged in\n")
            return 0 if argv[0] == "codex" else 1

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "MODELS.md")
            path.write_text(models.registry(found, "2026-12-24"))
            models.probe(None, which=which, runner=runner, write=path)
            text = path.read_text()
            with self.assertRaises(models.Refused):
                models.probe(None, which=which, runner=runner, write=Path(tmp, "missing.md"))
        self.assertIn("| codex | (default) | mid | models.py run --vendor codex | yes | yes |", text)
        self.assertIn("| gemini | (default) | mid | models.py run --vendor gemini | yes | no |", text)
        self.assertIn("| aider | (default) | mid | (no adapter) | no | no |", text)
        self.assertIn("| claude | opus | top | subagent | yes | yes | |", text)
        self.assertTrue(text.endswith("## Notes from past runs\n"))

    def test_mark_enabled_adds_the_column_to_an_old_registry(self):
        old = "# Models\n\n| Vendor | Model | Tier |\n|---|---|---|\n| codex | (default) | mid |\n\nnotes\n"
        new = models.mark_enabled(old, lambda vendor: False)
        self.assertIn("| Vendor | Model | Tier | Enabled |\n| --- | --- | --- | --- |\n", new)
        self.assertIn("| codex | (default) | mid | no |", new)
        self.assertTrue(new.endswith("\nnotes\n"))

    def test_probe_table(self):
        which = lambda name: f"/bin/{name}" if name in ("claude", "codex", "cursor-agent") else None
        table = models.probe(None, which=which, runner=fake_runner())
        self.assertIn("| codex | yes |", table)
        self.assertIn("| cursor-agent | yes |", table)
        self.assertNotIn("| claude |", table)

    def refused(self, vendor="codex", **kwargs):
        """Run `main` expecting exit 2, one error line and no CLI call."""
        calls, errors = [], io.StringIO()
        argv = ["run", "--vendor", vendor, "--brief", str(self.brief)]
        for name, value in kwargs.items():
            flag = "--" + name.replace("_", "-")
            argv += [flag] if value is True else [flag, str(value)]
        with contextlib.redirect_stderr(errors):
            code = models.main(argv, runner=fake_runner(calls=calls), git=lambda cwd: ("/g", "/g"))
        self.assertEqual((code, calls, errors.getvalue().count("\n")), (2, [], 1))
        return errors.getvalue()

    def test_write_and_review_need_cwd(self):
        for mode in ("write", "review"):
            self.assertIn("--cwd", self.refused(**{mode: True}))
        self.assertIn("--cwd", self.refused(write=True, cwd=""))

    def test_main_checkout_needs_override(self):
        for mode in ("write", "review"):
            self.assertIn("main checkout", self.refused(**{mode: True, "cwd": self.tmp}))
        models.run("codex", self.brief, write=True, cwd=self.tmp, allow_main_checkout=True,
                   runner=fake_runner(), git=lambda cwd: ("/g", "/g"))

    def test_worktree_and_non_git_folder_are_writable(self):
        for dirs in (("/g/worktrees/w", "/g"), None):
            result = models.run("codex", self.brief, write=True, cwd=self.tmp,
                                runner=fake_runner(), git=lambda cwd: dirs)
            self.assertEqual(result["mode"], "write")

    def test_read_only_run_skips_git_check(self):
        models.run("codex", self.brief, runner=fake_runner(), git=self.fail)

    def test_unsandboxed_vendor_needs_override_to_write(self):
        for mode in ("write", "review"):
            error = self.refused("cursor-agent", **{mode: True, "cwd": self.tmp})
            self.assertIn("--allow-unsandboxed", error)

    def test_named_out_needs_force(self):
        for name in ("mine.md", "other.md.err"):
            mine = self.tmp / name
            mine.write_text("keep")
            self.assertIn("--force", self.refused(out=self.tmp / name.removesuffix(".err")))
            self.assertEqual(mine.read_text(), "keep")
        models.run("codex", self.brief, out=self.tmp / "mine.md", force=True, runner=fake_runner())
        self.assertEqual((self.tmp / "mine.md").read_text(), "OK\n")

    def test_default_out_is_overwritten(self):
        for text in (b"first", b"second"):
            result = models.run("codex", self.brief, runner=fake_runner(output=text))
        self.assertEqual(Path(result["output_file"]).read_text(), "second")

    def test_review_uses_write_sandbox(self):
        calls = []
        result = models.run("codex", self.brief, review=True, cwd=self.tmp,
                            runner=fake_runner(calls=calls), git=lambda cwd: None)
        self.assertEqual(result["mode"], "review")
        self.assertIn("workspace-write", calls[0]["argv"])


if __name__ == "__main__":
    unittest.main()
