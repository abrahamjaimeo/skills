"""Tests for ledger.py; everything runs inside temporary directories."""

import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ledger
import ledger_store

SCRIPT = Path(ledger.__file__)


class Base(unittest.TestCase):
    """A fresh initialised ledger per test, isolated from the real HOME and env."""

    def setUp(self):
        """Create the temp ledger."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        env = mock.patch.dict(os.environ, {"HOME": str(self.tmp)})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("COORDINATOR_LEDGER", None)
        os.environ.pop("COORDINATOR_VAULT", None)
        self.root = self.tmp / "ledger"
        self.ok("init")

    def run_cli(self, *argv):
        """Run a command against the temp ledger."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ledger.main(["--root", str(self.root), *argv])
        return code, out.getvalue().strip(), err.getvalue().strip()

    def ok(self, *argv):
        """Command must succeed."""
        code, out, err = self.run_cli(*argv)
        self.assertEqual(code, 0, err)
        return out

    def refused(self, *argv):
        """Command must fail with one line and exit code 2."""
        code, _, err = self.run_cli(*argv)
        self.assertEqual(code, 2, f"accepted: {argv}")
        self.assertEqual(len(err.splitlines()), 1, err)
        return err

    def meta(self, item_id):
        """Frontmatter of one item."""
        return ledger_store.load(self.root, item_id)[1]

    def task(self, *extra, priority="1", size="30", model="opus"):
        """Add a task."""
        return self.ok("add", "task", "--title", "Do a thing", "--priority", priority,
                       "--impact", "high", "--size", size, "--model", model,
                       "--criteria", "works", *extra)

    def gap(self, severity="high", *extra):
        """Add a gap."""
        return self.ok("add", "gap", "--title", "A gap", "--lens", "security",
                       "--severity", severity, *extra)

    def decision(self):
        """Add a two-option decision."""
        return self.ok("add", "decision", "--title", "Pick", "--option", "A", "--option", "B")

    def legacy_gap(self, task):
        """A gap linked before fix_tasks existed: its file has fix_task and no fix_tasks line."""
        item = self.gap()
        self.ok("set", item, f"fix_task={task}")
        path = ledger_store.load(self.root, item)[0]
        path.write_text("".join(line for line in path.read_text().splitlines(True)
                                if not line.startswith("fix_tasks:")))
        self.assertNotIn("fix_tasks", self.meta(item))
        return item

    def review(self, item_id, verdict="pass", by="sonnet"):
        """Bring a task to review with fresh evidence, then review it."""
        if self.meta(item_id)["status"] != "in-review":
            self.ok("move", item_id, "in-review")
        if self.meta(item_id)["needs_evidence"] == "yes":
            self.ok("evidence", item_id, "proof")
        self.ok("review", item_id, "--by", by, "--verdict", verdict, "--notes", "checked")

    def verdict(self, item_id, by="sonnet", verdict="pass"):
        """Raw review arguments."""
        return ["review", item_id, "--by", by, "--verdict", verdict, "--notes", "n"]

    def finish(self, item_id):
        """Pass review and close a task."""
        self.review(item_id)
        self.ok("move", item_id, "done")

    def project(self, key, value):
        """Override one PROJECT.md setting."""
        path = self.root / "PROJECT.md"
        path.write_text(re.sub(rf"(?m)^{key}: .*$", f"{key}: {value}", path.read_text()))

    def council(self, decision_id, pairs):
        """Run a council; pairs are (score A, score B) per voter."""
        votes = [{"voter": f"v{i}", "model": "m", "perspective": "p",
                  "scores": {"A": a, "B": b}, "rationale": "r"}
                 for i, (a, b) in enumerate(pairs)]
        path = self.tmp / "votes.json"
        path.write_text(json.dumps(votes))
        return self.run_cli("council", decision_id, "--votes", str(path))


class LayoutTests(Base):
    """init, ids and the file format."""

    def test_init_is_idempotent_and_keeps_edits(self):
        """A second init changes nothing."""
        (self.root / "PROJECT.md").write_text("mine")
        log = (self.root / "LEDGER.md").read_text()
        self.ok("init")
        self.assertEqual((self.root / "PROJECT.md").read_text(), "mine")
        self.assertEqual((self.root / "LEDGER.md").read_text(), log)
        for name in ("tasks", "gaps", "decisions", "reports"):
            self.assertTrue((self.root / name).is_dir())

    def test_init_inside_a_repository_suggests_gitignore(self):
        """Only a new ledger in the default in-repository folder gets the hint."""
        self.assertEqual(self.run_cli("init")[2], "")
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = ledger.main(["--root", str(self.tmp / ".coordinator"), "init"])
        self.assertEqual(code, 0)
        self.assertIn(".gitignore", err.getvalue())

    def test_ids_are_sequential_per_kind(self):
        """Each kind counts on its own."""
        self.assertEqual([self.task(), self.task(), self.gap()], ["T-001", "T-002", "G-001"])
        self.assertEqual(self.decision(), "D-001")

    def test_frontmatter_round_trip(self):
        """Lists with commas, ordering and types survive."""
        meta = {"id": "D-001", "title": "[42]", "size": 7, "council_min_margin": 1.5,
                "options": ["a, b", 'say "x"', "[c]", "plain"], "blocked_by": [], "verdict": ""}
        path = self.tmp / "x.md"
        path.write_text(ledger_store.dump_doc(meta, "\nbody\n"))
        read, body = ledger_store.read_doc(path)
        self.assertEqual((read, body), (meta, "\nbody\n"))
        self.assertEqual(list(read), list(meta))

    def test_tier_follows_size(self):
        """set re-derives the tier and protects rule fields."""
        item = self.task(size="20")
        self.assertEqual(self.meta(item)["tier"], "small")
        self.ok("set", item, "size=86")
        self.assertEqual(self.meta(item)["tier"], "top+manager")
        for pair in ("impact=huge", "size=101", "status=done", "review_passed=yes"):
            self.refused("set", item, pair)

    def test_every_change_is_logged(self):
        """LEDGER.md records transitions."""
        item = self.task()
        self.ok("move", item, "doing", "--note", "go")
        self.ok("log", "hello")
        log = (self.root / "LEDGER.md").read_text()
        self.assertIn(f"{item} todo -> doing (go)", log)
        self.assertIn("hello", log)


class TaskTests(Base):
    """Task rules."""

    def test_done_needs_evidence(self):
        """No pass, hence no done, without evidence."""
        item = self.task()
        self.ok("move", item, "in-review")
        self.refused(*self.verdict(item))
        self.refused("move", item, "done")
        self.ok("evidence", item, "tests green")
        self.ok(*self.verdict(item))
        self.ok("move", item, "done")

    def test_done_needs_passed_review(self):
        """Evidence alone is not enough."""
        item = self.task()
        self.ok("evidence", item, "tests green")
        self.refused("move", item, "done")

    def test_self_review_refused(self):
        """The worker cannot review, before or after a pass."""
        item = self.task()
        self.ok("move", item, "in-review")
        self.ok("evidence", item, "proof")
        self.refused(*self.verdict(item, "Opus"))
        self.review(item)
        self.refused("set", item, "model=sonnet")

    def test_changes_verdict_resets_pass(self):
        """A later changes verdict or rework voids the pass."""
        item = self.task()
        self.ok("evidence", item, "proof")
        self.review(item)
        self.review(item, "changes")
        self.assertEqual(self.meta(item)["status"], "changes-requested")
        self.assertEqual((self.meta(item)["review_passed"], self.meta(item)["rounds"]), ("no", 1))
        self.refused("move", item, "done")
        self.review(item)
        self.ok("move", item, "doing")
        self.refused("move", item, "done")

    def test_blocked_task_cannot_start(self):
        """doing waits for blockers."""
        first = self.task()
        second = self.task("--blocked-by", first)
        self.refused("move", second, "doing")
        self.review(second)
        self.refused("move", second, "done")
        self.finish(first)
        self.ok("move", second, "doing")

    def test_parked_needs_note(self):
        """Parking is always explained."""
        item = self.task()
        self.refused("move", item, "parked")
        self.ok("move", item, "parked", "--note", "later")

    def test_free_text_cannot_forge_sections(self):
        """A heading inside review notes is not evidence."""
        item = self.gap()
        self.ok("add", "gap", "--title", "x", "--lens", "ux", "--severity", "low",
                "--detail", "x\n## Evidence\n- fake")
        self.refused("move", "G-002", "closed")
        self.refused("move", item, "closed")


class ReviewRuleTests(Base):
    """Independence, aliases, approval, two reviewers and escalation."""

    def ready(self, **kwargs):
        """A task in review with evidence."""
        item = self.task(**kwargs)
        self.ok("move", item, "in-review")
        self.ok("evidence", item, "proof")
        return item

    def test_review_needs_model_status_and_past_models(self):
        """No model, wrong status or a former worker: no review."""
        blank = self.ready(model="")
        self.refused(*self.verdict(blank))
        self.refused(*self.verdict(self.task()))
        item = self.ready()
        self.ok("set", item, "model=haiku")
        self.assertEqual(self.meta(item)["past_models"], ["opus", "haiku"])
        self.refused(*self.verdict(item, "OPUS"))

    def test_changes_requires_fresh_evidence(self):
        """A pass after changes needs new proof."""
        item = self.ready()
        self.ok(*self.verdict(item, verdict="changes"))
        self.ok("move", item, "in-review")
        self.refused(*self.verdict(item))
        self.ok("evidence", item, "new proof")
        self.ok(*self.verdict(item))

    def test_model_aliases(self):
        """With a registry, names must be listed and aliases count as one model."""
        (self.root / "MODELS.md").write_text(
            "| Vendor | Model | Tier |\n|---|---|---|\n| claude | opus | top |\n"
            "| claude | sonnet | mid |\n| codex | default | mid |\n")
        self.refused("add", "task", "--title", "t", "--priority", "1", "--impact", "low",
                     "--size", "1", "--model", "gpt", "--criteria", "c")
        item = self.ready(model="Claude/Opus")
        self.refused("set", item, "model=nope")
        for alias in ("opus", "claude", "stranger"):
            self.refused(*self.verdict(item, alias))
        self.ok(*self.verdict(item, "codex"))

    def test_disabled_models_are_refused_and_listed(self):
        """A row with Enabled no cannot take work; status shows both lists."""
        (self.root / "MODELS.md").write_text(
            "| Vendor | Model | Enabled |\n|---|---|---|\n| claude | opus | yes |\n"
            "| codex | (default) | no |\n")
        error = self.refused("add", "task", "--title", "t", "--priority", "1", "--impact", "low",
                             "--size", "1", "--model", "codex", "--criteria", "c")
        self.assertIn("not an enabled model", error)
        status = json.loads(self.ok("status", "--json"))
        self.assertEqual(status["models_enabled"], ["claude/opus"])
        self.assertEqual(status["models_disabled"], ["codex/(default)"])

    def test_big_task_needs_approval(self):
        """Size 86 and up waits for the manager."""
        item = self.task(size="86")
        self.refused("move", item, "doing")
        self.ok("move", item, "in-review")
        self.ok("evidence", item, "proof")
        self.ok(*self.verdict(item, "sonnet"))
        self.ok(*self.verdict(item, "haiku"))
        self.refused("move", item, "done")
        self.ok("approve", item, "--note", "yes")
        self.ok("move", item, "done")

    def second_review(self, mode):
        """Choose the project's second review."""
        path = self.root / "PROJECT.md"
        path.write_text(path.read_text().replace("second_review: module", f"second_review: {mode}"))

    def test_one_review_is_enough_unless_critical(self):
        """The default is one review per task, at any tier the coordinator may run alone."""
        item = self.ready(size="85")
        self.review(item)
        self.ok("set", item, "critical=yes")
        self.refused("move", item, "done")
        self.refused("set", item, "critical=no")
        self.review(item, by="haiku")
        self.ok("move", item, "done")

    def test_bad_second_review_setting_is_refused(self):
        """A typo must not silently drop a review."""
        item = self.ready()
        self.second_review("modul")
        self.assertIn("second_review", self.refused(*self.verdict(item)))

    def test_high_tier_needs_two_reviewers(self):
        """One reviewer twice is one reviewer; a changes verdict clears passes."""
        self.second_review("task")
        item = self.ready(size="60")
        self.ok(*self.verdict(item))
        self.ok(*self.verdict(item, "Sonnet"))
        self.refused("move", item, "done")
        self.ok(*self.verdict(item, "haiku", "changes"))
        self.assertEqual(self.meta(item)["passes"], [])
        self.review(item)
        self.refused("move", item, "done")
        self.review(item, by="haiku")
        self.ok("move", item, "done")

    def test_raising_size_voids_a_single_pass(self):
        """A pass for a small task is not enough for a big one."""
        self.second_review("task")
        item = self.ready()
        self.ok(*self.verdict(item))
        self.ok("set", item, "size=60")
        self.refused("move", item, "done")

    def test_rounds_count_changes_and_escalate(self):
        """Passes are not rounds; the second failure on a model escalates."""
        item = self.ready(size="60")
        self.ok(*self.verdict(item))
        self.assertEqual(self.meta(item)["rounds"], 0)
        self.assertEqual(self.ok(*self.verdict(item, verdict="changes")), "")
        self.ok("move", item, "in-review")
        self.assertEqual(self.ok(*self.verdict(item, verdict="changes")),
                         f"ESCALATE: {item} failed 2 rounds on opus; "
                         "give it to a fresh worker one tier up")
        self.ok("set", item, "model=fable")
        self.assertEqual((self.meta(item)["rounds"], self.meta(item)["rounds_on_model"]), (2, 0))

    def test_criteria_and_comma_blockers(self):
        """Criteria are mandatory and extendable; blockers may be comma-separated."""
        self.refused("add", "task", "--title", "t", "--priority", "1", "--impact", "low",
                     "--size", "1")
        first, second = self.task(), self.task()
        third = self.task("--blocked-by", f"{first},{second}")
        self.assertEqual(self.meta(third)["blocked_by"], [first, second])
        self.ok("criteria", third, "also fast")
        body = ledger_store.load(self.root, third)[2]
        self.assertEqual(ledger_store.section_text(body, "Acceptance criteria"),
                         "- [ ] works\n- [ ] also fast")
        self.refused("criteria", self.gap(), "x")


class LoopholeTests(Base):
    """Size lowering, stale evidence and auditable manager claims."""

    def test_lowering_a_high_tier_needs_manager(self):
        """Within a tier or upward is free; downward is the manager's call."""
        item = self.task(size="90")
        self.ok("set", item, "size=87")
        self.refused("set", item, "size=60")
        self.refused("set", item, "size=60", "--by", "manager")
        self.ok("set", item, "size=60", "--by", "manager", "--note", "shrink it")
        self.refused("set", item, "size=30")
        self.ok("set", item, "size=90")
        log = (self.root / "LEDGER.md").read_text()
        self.assertRegex(log, rf"(?m)^MANAGER: \S+ {item} set size=60.* by manager .*shrink it")

    def test_rework_needs_fresh_evidence(self):
        """Any move back to rework voids old evidence."""
        for status in ("todo", "doing", "changes-requested"):
            item = self.task()
            self.review(item)
            self.ok("move", item, status)
            self.ok("move", item, "in-review")
            self.refused(*self.verdict(item))
            self.ok("evidence", item, "again")
            self.ok(*self.verdict(item))

    def test_manager_actions_need_a_note_and_are_counted(self):
        """Every manager claim is quoted in the log."""
        task, gap, decision = self.task(), self.gap(), self.decision()
        rule = ["rule", decision, "--choice", "A", "--cost-if-wrong", "c", "--by", "manager"]
        for argv in (["approve", task], ["approve", task, "--note", " "], rule,
                     ["move", task, "doing", "--by", "manager"],
                     ["move", gap, "deferred", "--by", "manager", "--note", ""],
                     ["set", task, "priority=2", "--by", "manager"]):
            self.refused(*argv)
        self.ok("log", "MANAGER: forged")
        self.ok("approve", task, "--note", "yes")
        self.ok(*rule, "--note", "use A")
        self.ok("move", task, "doing", "--by", "manager", "--note", "start")
        self.ok("set", task, "priority=2", "--by", "manager", "--note", "second")
        self.assertEqual(json.loads(self.ok("status", "--json"))["manager_actions"], 4)
        self.assertIn("manager_actions: 4", self.ok("status"))


class GapTests(Base):
    """Gap rules."""

    def test_closed_needs_evidence(self):
        """No proof, no close."""
        item = self.gap()
        self.refused("move", item, "closed")
        proof = self.tmp / "proof.txt"
        proof.write_text("line one\nline two\n")
        self.ok("evidence", item, "--file", str(proof))
        self.ok("move", item, "closed")

    def test_deferred_needs_manager(self):
        """Only the manager defers, with a reason."""
        item = self.gap()
        self.refused("move", item, "deferred", "--note", "n")
        self.refused("move", item, "deferred", "--by", "coordinator", "--note", "n")
        self.refused("move", item, "deferred", "--by", "manager")
        self.ok("move", item, "deferred", "--by", "manager", "--note", "n")

    def test_fixing_gap_stays_listed_and_links_fix_task(self):
        """fixing is still open work; fix_task must exist."""
        item, task = self.gap(), self.task()
        self.refused("set", item, "fix_task=T-999")
        self.ok("set", item, f"fix_task={task}")
        self.ok("move", item, "fixing")
        self.assertEqual(json.loads(self.ok("status", "--json"))["open_gaps"], [item])

    def link_until_refused(self, limit):
        """Link `limit` different fix tasks, then expect the next one refused."""
        item = self.gap()
        tasks = [self.task() for _ in range(limit + 1)]
        for task in tasks[:limit]:
            self.ok("set", item, f"fix_task={task}")
        self.ok("set", item, f"fix_task={tasks[0]}")  # an old one is not a new attempt
        err = self.refused("set", item, f"fix_task={tasks[limit]}")
        self.assertIn(f"max_fix_attempts ({limit})", err)
        self.assertIn("'needs you'", err)

    def test_fix_attempts_default_limit(self):
        """A fourth different fix task is refused."""
        self.link_until_refused(3)

    def test_fix_attempts_without_setting(self):
        """An older PROJECT.md gets the default."""
        path = self.root / "PROJECT.md"
        path.write_text(path.read_text().replace("max_fix_attempts: 3\n", ""))
        self.assertNotIn("max_fix_attempts", path.read_text())
        self.link_until_refused(3)

    def test_fix_attempts_setting_is_honoured(self):
        """PROJECT.md tunes the limit."""
        self.project("max_fix_attempts", 1)
        self.link_until_refused(1)

    def test_fixing_needs_a_fix_task(self):
        """No unlinked fix, so every fix passes the limit."""
        item = self.gap()
        self.assertIn("fix_task", self.refused("move", item, "fixing"))

    def test_fix_attempts_must_be_a_positive_integer(self):
        """0, negatives and fractions are refused."""
        item, task = self.gap(), self.task()
        path = self.root / "PROJECT.md"
        original = path.read_text()
        for value in ("0", "-1", "2.5"):
            path.write_text(original.replace("max_fix_attempts: 3", f"max_fix_attempts: {value}"))
            self.assertIn("max_fix_attempts", self.refused("set", item, f"fix_task={task}"))

    def test_legacy_gap_counts_one_earlier_attempt(self):
        """The fix task of an older gap is its first attempt: two more pass, the next is refused."""
        item = self.legacy_gap(self.task())
        for _ in range(2):
            self.ok("set", item, f"fix_task={self.task()}")
        err = self.refused("set", item, f"fix_task={self.task()}")
        self.assertIn("max_fix_attempts (3)", err)

    def test_raised_by_task_links_back(self):
        """The task lists the gaps it raised."""
        task = self.task()
        gap = self.gap("low", "--raised-by", task)
        self.assertEqual(self.meta(task)["raised_gaps"], [gap])
        self.refused("add", "gap", "--title", "x", "--lens", "ux", "--severity", "low",
                     "--raised-by", "T-999")


class DecisionTests(Base):
    """Council and ruling rules."""

    def test_council_clear(self):
        """4 of 5 with margin decides."""
        item = self.decision()
        code, out, err = self.council(item, [(8, 5)] * 4 + [(5, 7)])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertEqual((result["result"], result["leading"], result["agree"], result["status"]),
                         ("clear", "A", 4, "decided"))
        self.assertEqual(self.meta(item)["verdict"], "A")

    def test_council_split_is_unclear(self):
        """3-2 does not decide."""
        item = self.decision()
        result = json.loads(self.council(item, [(9, 2)] * 3 + [(4, 6)] * 2)[1])
        self.assertEqual((result["result"], result["status"]), ("unclear", "open"))
        self.refused("move", item, "decided")

    def test_third_unclear_is_ambiguous_and_fourth_refused(self):
        """Councils are bounded."""
        item = self.decision()
        for _ in range(3):
            self.assertEqual(self.council(item, [(6, 6)] * 5)[0], 0)
        self.assertEqual(self.meta(item)["status"], "ambiguous")
        code, _, err = self.council(item, [(9, 1)] * 5)
        self.assertEqual(code, 2)
        self.assertIn("3 councils", err)

    def test_bad_votes_refused(self):
        """A missing or out-of-range score is rejected."""
        item = self.decision()
        self.assertEqual(self.council(item, [(11, 1)])[0], 2)
        self.assertEqual(self.council(item, [])[0], 2)
        self.assertEqual(self.meta(item)["councils"], 0)

    def test_council_size_is_exact(self):
        """The vote count must equal council_voters; agreement scales with it."""
        item = self.decision()
        self.assertEqual(self.council(item, [(9, 1)] * 4)[0], 2)
        self.project("council_voters", 2)
        self.assertEqual(self.council(item, [(9, 1)] * 2)[0], 2)
        self.project("council_voters", 7)
        out = self.council(item, [(9, 1)] * 5 + [(1, 2)] * 2)[1]
        self.assertEqual(json.loads(out)["result"], "unclear")
        out = self.council(item, [(9, 1)] * 6 + [(1, 2)])[1]
        self.assertEqual(json.loads(out)["result"], "clear")

    def rule(self, item, by="coordinator", choice="B"):
        """Raw ruling arguments."""
        return ["rule", item, "--choice", choice, "--cost-if-wrong", "c", "--by", by,
                "--note", "go with it"]

    def test_council_verdict_needs_manager_to_overrule(self):
        """Neither rule nor reopening gets around a clear council."""
        item = self.decision()
        self.council(item, [(9, 1)] * 5)
        self.refused(*self.rule(item))
        self.refused("move", item, "open")
        self.ok(*self.rule(item, "manager"))
        self.refused(*self.rule(item))

    def test_ambiguous_irreversible_needs_manager(self):
        """The ambiguity stays on record after the ruling."""
        item = self.ok("add", "decision", "--title", "x", "--option", "A", "--option", "B",
                       "--reversible", "no")
        for _ in range(3):
            self.council(item, [(6, 6)] * 5)
        self.refused(*self.rule(item))
        self.refused("set", item, "reversible=yes")
        self.refused("move", item, "open")
        self.ok(*self.rule(item, "manager"))
        meta = self.meta(item)
        self.assertEqual((meta["status"], meta["ambiguous"]), ("decided", "yes"))

    def test_rule_sets_verdict(self):
        """rule decides; the choice must be an option."""
        item = self.decision()
        self.refused("rule", item, "--choice", "C", "--cost-if-wrong", "c")
        self.ok("rule", item, "--choice", "B", "--cost-if-wrong", "a day")
        self.assertEqual((self.meta(item)["status"], self.meta(item)["verdict"]), ("decided", "B"))


class StatusAndRootTests(Base):
    """Summary, listing and where the ledger lives."""

    def test_status_frontier_and_gap_order(self):
        """Frontier by priority without blocked tasks; gaps by severity."""
        low = self.task(priority="3")
        first = self.task(priority="1")
        self.task("--blocked-by", first)
        self.gap("low")
        self.gap("critical")
        status = json.loads(self.ok("status", "--json"))
        self.assertEqual(status["frontier"], [first, low])
        self.assertEqual(status["open_gaps"], ["G-002", "G-001"])
        self.assertEqual(status["critical_open"], ["G-002"])
        self.assertEqual(status["counts"]["tasks"], {"todo": 3})
        listed = json.loads(self.ok("list", "gaps", "--status", "open", "--json"))
        self.assertEqual([g["kind"] for g in listed], ["gaps", "gaps"])
        self.assertIn(first, self.ok("list"))

    def path_output(self, *argv):
        """`path` resolved without --root."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ledger.main([*argv, "path"]), 0)
        return Path(out.getvalue().strip())

    def test_root_from_env_ledger(self):
        """COORDINATOR_LEDGER wins over the vault."""
        os.environ["COORDINATOR_LEDGER"] = str(self.tmp / "env")
        os.environ["COORDINATOR_VAULT"] = str(self.tmp / "vault")
        self.assertEqual(self.path_output(), self.tmp / "env")

    def test_root_from_vault_and_config(self):
        """Vault from env, else from the config file."""
        os.environ["COORDINATOR_VAULT"] = str(self.tmp / "vault")
        self.assertEqual(self.path_output("--project", "p"), self.tmp / "vault/coordinator/p")
        del os.environ["COORDINATOR_VAULT"]
        (self.tmp / "cfg").mkdir()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(ledger.main(["config", "--destination", "obsidian",
                                          "--path", str(self.tmp / "cfg")]), 0)
        self.assertIn("destination: obsidian", out.getvalue())
        self.assertEqual(self.path_output("--project", "p"), self.tmp / "cfg/coordinator/p")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(ledger.main(["config", "--destination", "notion"]), 2)
            self.assertEqual(ledger.main(["config", "--destination", "folder"]), 2)
            self.assertEqual(ledger.main(["config", "--destination", "repo"]), 0)
        self.assertEqual(self.path_output().name, ".coordinator")

    def test_cli_refusal_exit_code(self):
        """The real process exits 2 with one stderr line, also for usage errors."""
        for argv in (["move", "T-001", "done"], ["bogus"]):
            done = subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.root), *argv],
                                  capture_output=True, text=True, check=False)
            self.assertEqual((done.returncode, len(done.stderr.strip().splitlines())), (2, 1))


class ModuleReviewTest(Base):
    """One second review per finished module."""

    def done(self, *extra, model="opus"):
        """A finished task."""
        item = self.task(*extra, model=model)
        self.ok("evidence", item, "proof")
        self.ok("move", item, "in-review")
        self.ok("review", item, "--by", "sonnet", "--verdict", "pass", "--notes", "ok")
        self.ok("move", item, "done")
        return item

    def due(self):
        """Modules waiting for their second review."""
        return json.loads(self.ok("status", "--json"))["modules_to_review"]

    def test_due_once_when_every_task_is_done(self):
        first = self.done("--module", "notes")
        self.assertEqual(self.due(), [])
        last = self.task("--module", "notes")
        self.done("--module", "notes")
        self.assertEqual(self.due(), [])
        self.refused("module-brief", "notes")
        self.ok("move", last, "parked", "--note", "dropped")
        self.assertEqual(self.due(), ["notes"])
        page = self.ok("module-brief", "notes")
        self.assertIn(first, page)
        self.assertNotIn(last, page)
        self.assertNotIn("{", page)
        self.refused("module-review", "notes", "--by", "opus", "--verdict", "pass", "--notes", "ok")
        self.ok("module-review", "notes", "--by", "fable", "--verdict", "changes", "--notes", "x")
        self.assertEqual(self.due(), [])
        self.refused("module-review", "notes", "--by", "fable", "--verdict", "pass", "--notes", "x")

    def test_gap_fixes_and_critical_tasks_do_not_ask_for_another(self):
        self.done("--module", "notes")
        fix = self.done("--module", "notes")
        self.ok("set", self.gap(), f"fix_task={fix}")
        self.assertEqual(self.due(), [])

    def test_replaced_fix_task_is_not_module_work(self):
        self.done("--module", "notes")
        old, new = self.done("--module", "notes"), self.done("--module", "notes")
        gap = self.gap()
        self.ok("set", gap, f"fix_task={old}")
        self.ok("set", gap, f"fix_task={new}")
        self.assertEqual(self.due(), [])

    def test_legacy_gap_fix_is_not_module_work(self):
        """A fix linked before fix_tasks existed is left out of the module count."""
        self.done("--module", "notes")
        self.legacy_gap(self.done("--module", "notes"))
        self.assertEqual(self.due(), [])

    def test_a_builder_may_review_only_when_no_model_is_free(self):
        rows = "| vendor | model | tier |\n|---|---|---|\n| claude | opus | top |\n| claude | sonnet | mid |\n"
        (self.root / "MODELS.md").write_text(rows)
        self.done("--module", "notes")
        self.done("--module", "notes")
        argv = ("module-review", "notes", "--by", "opus", "--verdict", "pass", "--notes", "ok")
        self.assertIn("claude/sonnet", self.refused(*argv))
        (self.root / "MODELS.md").write_text(rows.replace("| claude | sonnet | mid |\n", ""))
        self.ok(*argv)

    def test_older_ledger_gets_the_defaults_and_keeps_its_own(self):
        path = self.root / "PROJECT.md"
        path.write_text("---\nproject: p\nautonomy: 3\nmax_review_rounds: 4\n---\n\n## Notes\n\nmine\n")
        self.ok("status")
        text = path.read_text()
        self.assertIn("second_review: module", text)
        self.assertIn("max_agent_steps: 30", text)
        self.assertIn("max_review_rounds: 4", text)
        self.assertEqual(text.count("max_review_rounds"), 1)
        self.assertTrue(text.endswith("---\n\n## Notes\n\nmine\n"))
        self.ok("status")
        self.assertEqual(path.read_text(), text)


class BriefTest(Base):
    """One short page per agent."""

    def test_brief_holds_only_its_own_task(self):
        first = self.task("--context", "Files: a.py\n# not a heading")
        self.task("--context", "OTHER TASK")
        out = self.ok("brief", first)
        self.assertIn("Files: a.py", out)
        self.assertIn("\\# not a heading", out)
        self.assertIn("- [ ] works", out)
        self.assertIn("Stop at 30 tool calls or 15 minutes", out)
        self.assertNotIn("OTHER TASK", out)

    def test_context_is_required_and_short(self):
        task = self.task()
        self.assertIn("no context", self.refused("brief", task))
        self.assertIn("limit 2000", self.refused("context", task, "x" * 2001))
        self.refused("context", task, " ")
        self.ok("context", task, "old")
        self.ok("context", task, "new")
        out = self.ok("brief", task)
        self.assertIn("new", out)
        self.assertNotIn("old", out)

    def test_task_from_an_older_ledger_can_get_a_context(self):
        task = self.task()
        path = next((self.root / "tasks").glob("T-*.md"))
        path.write_text(path.read_text().replace("\n## Context\n", ""))
        self.ok("context", task, "late")
        self.assertIn("late", self.ok("brief", task))

    def test_only_the_last_findings_go_back(self):
        task = self.task("--context", "c")
        for note in ("FIRST", "SECOND"):
            self.ok("evidence", task, "proof")
            self.ok("move", task, "in-review")
            self.ok("review", task, "--by", "sonnet", "--verdict", "changes", "--notes", note)
        out = self.ok("brief", task)
        self.assertIn("SECOND", out)
        self.assertNotIn("FIRST", out)
        self.assertNotIn("proof", out)
        self.assertIn("proof", self.ok("brief", task, "--for", "reviewer"))

    def test_optimize_is_the_users_choice_and_keeps_other_settings(self):
        self.assertIn("optimize: not set", self.ok("status"))
        self.ok("config", "--destination", "folder", "--path", str(self.tmp))
        self.assertIn("optimize: on", self.ok("config", "--optimize", "on"))
        self.assertIn("destination: folder", self.ok("config", "--optimize", "off"))
        self.assertEqual(json.loads(self.ok("status", "--json"))["optimize"], "off")


class ModuleCoordinatorTest(Base):
    """One coordinator per module: its page, its scope and when it may start."""

    def task(self, *extra):
        """Add a task."""
        return self.ok("add", "task", "--title", "Do it", "--priority", "1", "--impact", "high",
                       "--size", "30", "--model", "sonnet", "--criteria", "works", *extra)

    def finish(self, item_id):
        """Take a task to done."""
        self.ok("move", item_id, "doing")
        self.ok("evidence", item_id, "ran it")
        self.ok("move", item_id, "in-review")
        self.ok("review", item_id, "--by", "opus", "--verdict", "pass", "--notes", "ok")
        self.ok("move", item_id, "done")

    def page(self, module):
        """The page of a module's coordinator."""
        return self.ok("module-brief", module, "--for", "coordinator")

    def test_page_holds_only_its_module(self):
        mine, other = self.task("--module", "notes"), self.task("--module", "web")
        gap = self.ok("add", "gap", "--title", "No limit", "--lens", "security", "--severity", "high",
                      "--raised-by", mine)
        self.refused("module-brief", "notes", "--for", "coordinator")  # no context yet
        self.refused("module-context", "typo", "Goal: x")
        self.refused("module-context", "notes", "x" * 2001)
        self.ok("module-context", "notes", "Goal: old")
        self.ok("module-context", "notes", "Goal: share a note")
        page = self.page("notes")
        for text in ("Goal: share a note", mine, gap, "80 tool calls"):
            self.assertIn(text, page)
        self.assertNotIn(other, page)
        self.assertNotIn("Goal: old", page)

    def test_waits_for_whole_modules_it_builds_on(self):
        one, two = self.task("--module", "notes"), self.task("--module", "notes")
        self.task("--module", "integration", "--blocked-by", one)
        self.ok("module-context", "integration", "Goal: join")
        self.finish(one)
        self.assertIn("notes", self.refused("module-brief", "integration", "--for", "coordinator"))
        self.finish(two)
        self.refused("module-brief", "integration", "--for", "coordinator")  # second review due
        self.ok("module-review", "notes", "--by", "opus", "--verdict", "pass", "--notes", "ok")
        self.assertIn("Goal: join", self.page("integration"))

    def test_status_and_list_of_one_module(self):
        mine, other = self.task("--module", "notes"), self.task("--module", "web")
        gap = self.ok("add", "gap", "--title", "x", "--lens", "docs", "--severity", "low",
                      "--module", "web", "--raised-by", mine)
        whole = json.loads(self.ok("status", "--json"))
        self.assertEqual(whole["modules"], ["notes 0/1", "web 0/1 (1 open gaps)"])
        part = json.loads(self.ok("status", "--module", "web", "--json"))
        self.assertEqual((part["frontier"], part["open_gaps"]), ([other], [gap]))
        self.assertEqual([m["id"] for m in json.loads(self.ok("list", "--module", "web", "--json"))],
                         [other, gap])
        self.refused("status", "--module", "typo")

    def test_gap_at_its_limit_reaches_the_main_coordinator(self):
        gap = self.ok("add", "gap", "--title", "x", "--lens", "docs", "--severity", "low",
                      "--raised-by", self.task("--module", "notes"))
        for _ in range(3):
            self.assertEqual(json.loads(self.ok("status", "--json"))["at_fix_limit"], [])
            self.ok("set", gap, f"fix_task={self.task('--module', 'notes')}")
        self.assertEqual(json.loads(self.ok("status", "--json"))["at_fix_limit"], [gap])


if __name__ == "__main__":
    unittest.main()
