"""Tests for run_trace.py, with made-up transcripts in a temporary home."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ledger
import run_trace


def line(kind, minute, **message):
    """One transcript line."""
    return json.dumps({"type": kind, "timestamp": f"2026-01-01T10:{minute:02d}:00.000Z",
                       "message": message})


def reply(minute, number, context, tool=True, output=10):
    """An assistant line; most of the context is re-read."""
    return line("assistant", minute, id=f"m{number}", model="sonnet",
                content=[{"type": "tool_use" if tool else "text", "text": "SECRET"}],
                usage={"input_tokens": 1, "cache_creation_input_tokens": 0,
                       "cache_read_input_tokens": context - 1, "output_tokens": output})


class TraceTest(unittest.TestCase):
    """What is measured, what is flagged and what is kept."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        env = mock.patch.dict(os.environ, {"HOME": str(self.home),
                                           "COORDINATOR_LEDGER": str(self.home / "ledger")})
        env.start()
        self.addCleanup(env.stop)
        for name in ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_SESSION_ID", "COORDINATOR_VAULT"):
            os.environ.pop(name, None)
        self.assertEqual(self.call(ledger, "init")[0], 0)
        self.agents = self.home / ".claude/projects/p/s1/subagents"
        self.agents.mkdir(parents=True)
        (self.home / ".claude/projects/p/s1.jsonl").write_text(reply(0, 1, 100, tool=False))

    def call(self, module, *argv):
        """Exit code, stdout and stderr of a command."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = module.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def agent(self, name, lines, **meta):
        """Write one subagent transcript."""
        (self.agents / f"agent-{name}.jsonl").write_text("\n".join(lines))
        (self.agents / f"agent-{name}.meta.json").write_text(json.dumps(meta))

    def saved(self):
        """The one trace file in the ledger."""
        (path,) = (self.home / "ledger/traces").glob("*.json")
        return path.read_text()

    def test_repeated_lines_of_one_reply_count_once(self):
        self.agent("a", [reply(1, 1, 1000, output=1), reply(1, 1, 1000), reply(3, 2, 3000, tool=False)],
                   description="T-001 build")
        self.assertEqual(self.call(run_trace, "--session", "s1")[0], 0)
        row = json.loads(self.saved())["agents"][1]
        self.assertEqual((row["label"], row["steps"], row["tokens"], row["minutes"]),
                         ("T-001 build", 2, 4020, 2.0))
        self.assertEqual((row["start_context"], row["peak_context"]), (1000, 3000))
        self.assertTrue(row["finished"])

    def test_a_notice_of_claude_code_does_not_replace_the_model(self):
        notice = line("assistant", 2, id="m2", model="<synthetic>", content=[], usage={"input_tokens": 0, "output_tokens": 0})
        self.agent("a", [reply(1, 1, 1000, tool=False), notice], description="T-001 build")
        self.call(run_trace, "--session", "s1")
        self.assertEqual(json.loads(self.saved())["agents"][1]["model"], "sonnet")

    def test_time_starts_at_the_first_message(self):
        """An agent's transcript opens with a line dated when the session started."""
        early = json.dumps({"type": "attachment", "timestamp": "2026-01-01T09:00:00Z"})
        self.agent("a", [early, reply(1, 1, 100), reply(3, 2, 100, tool=False)], description="T-001")
        self.call(run_trace, "--session", "s1")
        self.assertEqual(json.loads(self.saved())["agents"][1]["minutes"], 2.0)

    def test_flags_long_and_stalled_agents(self):
        self.agent("a", [reply(1, n, 100) for n in range(31)], description="T-001 build")
        self.agent("b", [reply(1, 1, 100)], description="T-002 build", finished=True)
        total = json.loads((self.call(run_trace, "--session", "s1"), self.saved())[1])["total"]
        self.assertEqual(total["over_limit"], ["T-001 build"])
        self.assertEqual(total["stalled"], ["T-001 build"])

    def test_a_module_counts_its_coordinator_and_every_agent_below(self):
        self.agent("m", [reply(1, n, 100) for n in range(40)], description="module notes: coordinate")
        self.agent("w", [reply(1, 1, 100, tool=False)], description="T-001 build", parentAgentId="m")
        self.agent("x", [reply(1, 1, 100, tool=False)], description="scout", parentAgentId="w")
        self.agent("o", [reply(1, 1, 100, tool=False)], description="T-002 build")
        out = self.call(run_trace, "--session", "s1")[1]
        total = json.loads(self.saved())["total"]
        self.assertEqual(total["modules"]["notes"], {"tokens": 42 * 110, "agents": 2,
                                                     "coordinators": 1, "coordinator_minutes": 0.0})
        self.assertEqual((total["agents"], total["module_coordinators"]), (3, 1))
        self.assertEqual(total["over_limit"], [])
        self.assertEqual(total["stalled"], ["module notes: coordinate"])
        self.assertIn("module notes: 4,620 tokens", out)

    def test_a_coordinator_waiting_for_its_agent_is_not_stalled(self):
        self.agent("m", [reply(1, 1, 100)], description="module notes: coordinate")
        self.agent("w", [reply(1, 1, 100)], description="T-001 build", parentAgentId="m")
        self.call(run_trace, "--session", "s1")
        self.assertEqual(json.loads(self.saved())["total"]["stalled"], ["T-001 build"])

    def test_an_agent_that_got_a_tool_result_still_owes_a_reply(self):
        self.agent("a", [reply(1, 1, 100, tool=False), line("user", 2, content="more")],
                   description="T-001")
        self.call(run_trace, "--session", "s1")
        self.assertFalse(json.loads(self.saved())["agents"][1]["finished"])

    def test_proposals_only_when_the_user_turned_them_on(self):
        self.agent("a", [reply(1, 1, 90_000, tool=False)], description="T-001")
        out = self.call(run_trace, "--session", "s1")[1]
        self.assertIn("optimize: not set", out)
        self.assertNotIn("fewer tools", out)
        self.call(ledger, "config", "--optimize", "on")
        self.assertIn("fewer tools", self.call(run_trace, "--session", "s1")[1])
        self.call(ledger, "config", "--optimize", "off")
        self.assertNotIn("fewer tools", self.call(run_trace, "--session", "s1")[1])

    def test_keeps_no_text_from_the_transcript(self):
        self.agent("a", [reply(1, 1, 100), "{broken", "[]"], description="T-001")
        out = self.call(run_trace, "--session", "s1")[1]
        self.assertNotIn("SECRET", out + self.saved())

    def test_since_and_vendor_runs(self):
        runs = [{"ended": f"2026-01-01T{h}:00Z", "session": "s1", "label": f"T-00{i}", "vendor": "codex",
                 "model": "x", "mode": "write", "seconds": 60, "exit_code": i, "timed_out": False}
                for i, h in enumerate(("09", "11"))]
        (self.home / "ledger/runs.jsonl").write_text("\n".join(map(json.dumps, runs)))
        out = self.call(run_trace, "--session", "s1", "--since", "2026-01-01T10:30Z")[1]
        self.assertIn("tokens: not measured", out)
        self.assertIn("vendor runs: 1 ", out)
        self.assertIn("vendor_failures: T-001", out)

    def test_review_figures_come_from_the_ledger(self):
        rows = [("first", "pass"), ("first", "pass"), ("first", "changes"), ("repeat", "pass"),
                ("second", "pass"), ("module", "changes")]
        (self.home / "ledger/reviews.jsonl").write_text("\n".join(
            json.dumps({"kind": k, "verdict": v, "tasks": ["T-001"]}) for k, v in rows))
        out = self.call(run_trace, "--session", "s1")[1]
        self.assertIn("first review: 2 of 3 tasks passed (67%)", out)
        self.assertIn("second review of a task: 0 of 1", out)
        self.assertIn("second review of a module: 1 of 1", out)

    def test_refuses_without_a_ledger_or_with_a_bad_time(self):
        self.assertEqual(self.call(run_trace, "--since", "yesterday")[0], 2)
        self.assertEqual(self.call(run_trace, "--root", str(self.home / "none"))[0], 2)


if __name__ == "__main__":
    unittest.main()
