"""Tests for agent_map.py: who did what is read from the ledger and the transcripts, never guessed."""

import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import agent_map
import ledger_store
import report
from test_ledger import Base

START = datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(minutes=30)


def claude(label, minute, **changes):
    """One row as run_trace.py measures it."""
    return {"label": label, "vendor": "claude", "model": "claude-sonnet", "tokens": 1000, "minutes": 2.0,
            "started": (START + timedelta(minutes=minute)).isoformat(), "finished": True, **changes}


def vendor(label, minute, **changes):
    """One row of runs.jsonl."""
    return {"ended": (START + timedelta(minutes=minute, seconds=60)).isoformat(), "session": "s", "label": label, "vendor": "codex",
            "model": "default", "mode": "review", "seconds": 60, "exit_code": 0, "timed_out": False, **changes}


class AgentMapTest(Base):
    def notes(self, item, section, text):
        """Write a ledger section as it would look at that moment of the run."""
        path, meta, body = ledger_store.load(self.root, item)
        ledger_store.save(self.root, path, meta, ledger_store.append_section(body, section, text), "test")

    def when(self, minute):
        return (START + timedelta(minutes=minute)).strftime("%Y-%m-%dT%H:%MZ")

    def described(self, claude_agents, vendors=()):
        found = agent_map.describe(self.root, [claude("coordinator", 0, model="claude-opus"), *claude_agents], list(vendors))
        self.assertEqual(report.agents_errors(found), [])
        return found, {a["name"]: a for a in found["agents"]}

    def test_a_review_that_asked_for_changes_leads_to_the_fix_and_the_second_review(self):
        self.task()
        for minute, verdict, words in ((6, "changes", "Fails on empty notes."), (14, "pass", "Works now.")):
            self.notes("T-001", "Review notes", f"### Round 1 — codex — {verdict}\n\n{self.when(minute)}\n\n{words}\n")
        for minute, words in ((3, "added export"), (10, "handles empty notes")):
            self.notes("T-001", "Evidence", f"- {self.when(minute)} {words}")
        _, by = self.described([claude("T-001 build", 1), claude("T-001 fix round 1", 8)], [vendor("T-001-review", 5), vendor("T-001-r2", 12)])
        build, first, fix, second = (by[n] for n in ("T-001 build", "T-001-review", "T-001 fix round 1", "T-001-r2"))
        self.assertEqual([a["kind"] for a in (build, first, fix, second)], ["build", "review", "fix", "review"])
        self.assertEqual([a["did"] for a in (build, first, fix, second)], ["added export", "Fails on empty notes.", "handles empty notes", "Works now."])
        self.assertEqual([a.get("verdict") for a in (build, first, fix, second)], [None, "changes", None, "pass"])
        self.assertEqual([a["from"] for a in (first, fix, second)], [[build["id"]], [first["id"]], [fix["id"]]])
        self.assertEqual((fix["round"], second["round"]), (2, 2))
        self.assertNotIn("tokens", first)

    def test_what_nobody_recorded_is_left_out(self):
        self.task()
        _, by = self.described([claude("T-001 build", 1), claude("T-001 review", 5), claude("read billing", 0, finished=False)])
        self.assertNotIn("verdict", by["T-001 review"])
        self.assertFalse(any("did" in a for a in by.values()))
        self.assertEqual((by["read billing"]["kind"], by["read billing"]["state"]), ("scout", "unfinished"))

    def test_modules_gaps_and_failed_runs(self):
        self.task("--module", "Billing")
        self.task("--module", "Billing", "--blocked-by", "T-001")
        self.gap()
        self.ok("set", "G-001", "fix_task=T-002")
        found, by = self.described([claude("module Billing: coordinate", 1, id="hub"), claude("T-001 build", 2, id="b", parent="hub"), claude("T-002 build", 6, parent="gone")],
                                   [vendor("T-002-review", 9, exit_code=1), vendor("Billing module review", 12)])
        self.assertEqual((by["module Billing: coordinate"]["kind"], by["module Billing: coordinate"]["module"]), ("coordinator", "Billing"))
        self.assertEqual((by["T-001 build"]["parent"], by["T-001 build"]["module"]), ("hub", "Billing"))
        self.assertEqual((by["T-002 build"]["parent"], by["T-002 build"]["from"]), ("hub", ["b"]))
        self.assertEqual((by["T-002-review"]["parent"], by["Billing module review"]["parent"]), ("hub", by["coordinator"]["id"]))
        self.assertEqual(by["T-002-review"]["state"], "failed")
        self.assertEqual(by["Billing module review"]["from"], ["b", by["T-002-review"]["id"]])
        self.assertEqual([t.get("fixes") for t in found["tasks"]], [None, "G-001"])

    def test_labels_tell_what_an_agent_was_for(self):
        for label, kind in {"T-003 build": "build", "Review T-003 round 2": "review", "T-003-re": "review", "sweep 2 testing": "sweep", "SMS scout: routes": "scout",
                            "T-003 integrate": "integrate", "v2": "vote", "Rename files": "other"}.items():
            self.assertEqual(agent_map.kind_of_label(label), kind, label)

    def test_a_second_run_keeps_the_words_written_by_hand(self):
        folder = self.root / "reports" / "R-001"
        self.assertEqual(agent_map.main([str(folder), "--root", str(self.root), "--session", ""]), 0)
        path = folder / "agents.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["agents"][0]["did"], data["summary"] = "Led the work.", "One run."
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(agent_map.main([str(folder), "--root", str(self.root), "--session", ""]), 0)
        again = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual((again["agents"][0]["did"], again["summary"]), ("Led the work.", "One run."))

    def test_a_report_reads_the_agents_itself_from_the_request_that_loaded_the_skill(self):
        self.task()
        home, folder = self.root.parent / "claude", self.root / "reports" / "R-001"
        logs = home / "projects" / "p" / "sess"
        (logs / "subagents").mkdir(parents=True)
        folder.mkdir(parents=True)

        def line(kind, minute, content, **message):
            return json.dumps({"type": kind, "timestamp": (START + timedelta(minutes=minute)).isoformat(), "message": {"content": content, **message}})

        def reply(minute, *blocks):
            return line("assistant", minute, list(blocks), id=f"m{minute}", model="claude-opus", usage={"input_tokens": 100, "output_tokens": 0})
        skill = {"type": "tool_use", "name": "Skill", "input": {"skill": "coordinator"}}
        logs.with_suffix(".jsonl").write_text("\n".join([line("user", 0, "a roadmap"), reply(1), line("user", 5, "build it"), reply(6, skill), reply(7)]), encoding="utf-8")
        for ident, label, minute in (("aa", "explore: docs", 1), ("bb", "T-001 build", 8)):
            (logs / "subagents" / f"agent-{ident}.jsonl").write_text(reply(minute), encoding="utf-8")
            (logs / "subagents" / f"agent-{ident}.meta.json").write_text(json.dumps({"description": label}), encoding="utf-8")
        (folder / "report.json").write_text(json.dumps({"id": "R-001", "title": "T", "kind": "delivery", "summary": "S", "items": []}), encoding="utf-8")
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(home), "CLAUDE_CODE_SESSION_ID": "sess"}):
            told = report.render(folder / "report.json")
            again = report.render(folder / "report.json")
        found = json.loads((folder / "v1.json").read_text(encoding="utf-8"))["agents"]
        self.assertEqual([(a["name"], a["tokens"]) for a in found["agents"]], [("coordinator", 200), ("T-001 build", 100)])
        self.assertIn("without a result", told["warning"])
        self.assertTrue(again["unchanged"])


if __name__ == "__main__":
    unittest.main()
