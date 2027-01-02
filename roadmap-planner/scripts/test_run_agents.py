"""The agents of a roadmap are read from the session that made it, and other work of that session is left out."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import roadmap
import run_agents

PLAN = {"id": "r", "title": "R", "summary": "S", "lang": "es", "overview": {"headline": "H", "fits": "F", "use_cases": ["U"]},
        "items": [{"id": "a", "title": "A", "duration": 1, "needs": []}]}


class RunAgentsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.rows, self.minute = [], 0
        self.logs = self.home / "projects" / "p"
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": temp.name, "CLAUDE_CODE_SESSION_ID": "sess-1"})
        env.start()
        self.addCleanup(env.stop)

    def folder(self, name="roadmap", **changes):
        path = self.home / name / "roadmap.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({**PLAN, **changes}), encoding="utf-8")
        return path

    def row(self, kind, content, **message):
        self.minute += 1
        return {"type": kind, "timestamp": f"2026-01-01T{self.minute // 60:02}:{self.minute % 60:02}:00.000Z", "cwd": str(self.home), "message": {"content": content, **message}}

    def ask(self, text="please"):
        self.rows.append(self.row("user", text))

    def call(self, name, ident="", **given):
        """One reply of 100 tokens that uses a tool, and the tool's answer."""
        ident = ident or f"c{self.minute}"
        self.rows.append(self.row("assistant", [{"type": "tool_use", "id": ident, "name": name, "input": given}], id=f"m{self.minute}", model="claude-opus", usage={"input_tokens": 90, "output_tokens": 10}))
        self.rows.append(self.row("user", [{"type": "tool_result", "tool_use_id": ident}]))

    def agent(self, ident, name, **meta):
        """An agent started by the main conversation, or by the agent named in parentAgentId."""
        if "parentAgentId" not in meta:
            self.call("Agent", f"use-{ident}", description=name)
        folder = self.logs / "sess-1" / "subagents"
        folder.mkdir(parents=True, exist_ok=True)
        rows = [self.row("user", "q"), self.row("assistant", [{"type": "text", "text": "private words"}], id="x", model="claude-haiku", usage={"input_tokens": 5, "output_tokens": 2})]
        (folder / f"agent-{ident}.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
        (folder / f"agent-{ident}.meta.json").write_text(json.dumps({"description": name, "toolUseId": f"use-{ident}", "agentType": "x", **meta}), encoding="utf-8")

    def save(self):
        self.logs.mkdir(parents=True, exist_ok=True)
        (self.logs / "sess-1.jsonl").write_text("\n".join(map(json.dumps, self.rows)) + '\n{"half', encoding="utf-8")

    def render(self, path, command="render", *more):
        """Save the transcript so far and run the script, as the running call would."""
        self.save()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(roadmap.main([command, str(path), *more]), 0)
        told = json.loads(out.getvalue())
        data = json.loads(Path(told["html"]).with_suffix(".json").read_text(encoding="utf-8"))
        if command == "render":
            self.call("Bash", command=f"python3 /x/roadmap.py render {path}")
        return told, data.get("agents")

    def test_a_planner_that_worked_alone_is_recorded(self):
        path = self.folder()
        self.ask("other work")
        self.call("Bash", command="ls")
        self.ask("a roadmap")
        self.call("Skill", skill="roadmap-planner")
        self.call("Write", file_path=str(path))
        told, found = self.render(path)
        self.assertEqual((told["agents"], told.get("agents_without_result")), (1, None))
        main = found["agents"][0]
        self.assertEqual((main["model"], main["tokens"], main["kind"], main["minutes"]), ("claude-opus", 200, "coordinator", 4))
        self.assertIn("Trabajó solo", main["did"])

    def test_agents_it_started_keep_the_measured_numbers_and_take_its_words(self):
        path = self.folder(agents={"agents": [{"id": "s1", "name": "Explore: billing", "kind": "scout", "tokens": 999, "did": "Found two."},
                                              {"id": "g", "name": "git history", "kind": "scout", "vendor": "gemini", "from": ["s1"]}]})
        self.ask()
        self.call("Skill", skill="roadmap-planner")
        self.agent("aa", "explore: billing")
        self.agent("bb", "explore: docs")
        self.agent("cc", "check a fact", parentAgentId="bb")
        told, found = self.render(path)
        by = {a["id"]: a for a in found["agents"]}
        self.assertEqual(set(by), {"main-sess-1", "aa", "bb", "cc", "g"})
        self.assertEqual((by["aa"]["tokens"], by["aa"]["did"], by["cc"]["parent"], by["g"]["from"], by["g"]["parent"]), (7, "Found two.", "bb", ["aa"], "main-sess-1"))
        self.assertEqual(told["agents_without_result"], ["explore: docs", "check a fact", "git history"])
        self.assertNotIn("private words", json.dumps(found))

    def test_work_of_another_skill_between_two_versions_is_left_out(self):
        path = self.folder()
        self.ask()
        self.call("Skill", skill="roadmap-planner")
        self.agent("aa", "explore: docs")
        self.render(path)
        self.ask("build it")
        self.call("Skill", skill="coordinator")
        self.agent("bb", "T-001 build")
        self.agent("cc", "T-001 review", parentAgentId="bb")
        self.ask("update the roadmap")
        self.folder(title="R2")
        told, found = self.render(path)
        self.assertEqual(told["version"], 2)
        self.assertEqual([a["id"] for a in found["agents"]], ["main-sess-1", "aa"])
        self.assertEqual(found["agents"][0]["tokens"], 300)

    def test_a_roadmap_edited_in_the_middle_of_other_work_ends_at_its_last_touch(self):
        path = self.folder()
        self.ask()
        self.call("Skill", skill="coordinator")
        self.ask("add this to the roadmap and build it")
        self.call("Bash", command=f"RP=/x/roadmap.py; python3 $RP check {path} >/dev/null && python3 $RP render {path} && ls")
        self.agent("bb", "T-001 build")
        self.call("Bash", command="ls")
        self.rows.append(self.row("user", "<task-notification>done"))
        self.call("Bash", command="ls")
        self.save()
        self.assertEqual([(a["id"], a["tokens"]) for a in run_agents.record(path.parent, "sess-1")], [("main-sess-1", 100)])

    def test_a_check_and_a_render_in_one_command_end_the_work_at_the_next_request(self):
        path = self.folder()
        self.ask()
        self.call("Skill", skill="roadmap-planner")
        self.call("Bash", command=f"python3 /x/roadmap.py check {path} && python3 /x/roadmap.py render {path}")
        self.ask("something else")
        self.agent("bb", "other work")
        self.save()
        self.assertEqual([(a["id"], a["tokens"]) for a in run_agents.record(path.parent, "sess-1")], [("main-sess-1", 200)])

    def test_the_path_is_found_through_variables_moves_and_scripts(self):
        path = self.folder()
        here, name = os.path.realpath(path.parent), path.parent.name
        for command in (f"S=/t; R={path.parent}; cd $R/..; python3 /x/roadmap.py render $R/roadmap.json | head",
                        f"cd /\ncd {self.home}\npython3 - <<'E'\ncd /nowhere\nE\npython3 /x/roadmap.py render {name}/roadmap.json; ls",
                        f"export R='{path.parent}' && python3 \"$RP\" render \"${{R}}/roadmap.json\""):
            self.assertEqual(run_agents.touched({"name": "Bash", "input": {"command": command}}, "/"), [(here, True)], command)
        for command in ("python3 /x/roadmap.py render $X/roadmap.json", "R=$(pwd); python3 /x/roadmap.py render $R/roadmap.json", "python3 /x/roadmap.py render gone/roadmap.json"):
            self.assertEqual(run_agents.touched({"name": "Bash", "input": {"command": command}}, str(self.home)), [("?", True)], command)
        self.assertEqual(run_agents.touched({"name": "Bash", "input": {"command": "grep render roadmap.py > out.txt"}}, "/"), [])

    def test_a_folder_moved_after_its_first_version_keeps_the_work_of_both(self):
        path = self.folder("new")
        self.ask()
        self.call("Skill", skill="roadmap-planner")
        self.call("Write", file_path=str(self.home / "old" / "roadmap.json"))
        self.call("Bash", command="python3 /x/roadmap.py render old/roadmap.json")
        self.ask("move it")
        self.call("Bash", command=f"mv old new; python3 /x/roadmap.py render {path}")
        self.save()
        self.assertEqual([a["tokens"] for a in run_agents.record(path.parent, "sess-1")], [400])

    def test_two_roadmaps_in_one_session_keep_their_own_agents(self):
        one, two = self.folder("one"), self.folder("two")
        self.ask()
        self.call("Skill", skill="roadmap-planner")
        self.agent("aa", "explore: one")
        self.render(one)
        self.ask()
        self.call("Skill", skill="roadmap-planner")
        self.agent("bb", "explore: two")
        found = self.render(two)[1]
        self.assertEqual([a["id"] for a in found["agents"]], ["main-sess-1", "bb"])

    def test_an_agent_that_plans_is_the_planner(self):
        path = self.folder()
        self.ask()
        self.call("Agent", "use-aa", description="plan it")
        outer, self.rows = self.rows, []
        self.agent("aa", "plan it", parentAgentId="none")
        self.rows = []
        self.ask()
        self.call("Write", file_path=str(path))
        (self.logs / "sess-1/subagents/agent-aa.jsonl").write_text("\n".join(map(json.dumps, self.rows)), encoding="utf-8")
        self.rows = outer
        found = self.render(path)[1]
        self.assertEqual([(a["id"], a["kind"]) for a in found["agents"]], [("aa", "coordinator")])

    def test_a_past_session_can_be_added_without_a_new_version(self):
        path = self.folder()
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": ""}):
            self.ask()
            told, found = self.render(path)
            self.assertEqual((told["agents"], found), (0, None))
            self.rows[-2]["message"]["content"][0]["input"]["command"] = "python3 /x/roadmap.py render roadmap/roadmap.json"
            told, found = self.render(path, "agents", "--session", "sess-1")
        self.assertEqual((told["version"], told["agents"]), (1, 1))
        self.assertFalse((path.parent / "v2.json").exists())
        self.assertFalse(self.render(path)[0]["changed"])

    def test_an_unreadable_transcript_does_not_stop_the_roadmap(self):
        path = self.folder()
        err = io.StringIO()
        with mock.patch("run_agents.read_rows", side_effect=KeyError("x")), contextlib.redirect_stderr(err):
            self.assertEqual(self.render(path)[0]["agents"], 0)
        self.assertIn("could not be read", err.getvalue())


if __name__ == "__main__":
    unittest.main()
