import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import roadmap

os.environ.pop("CLAUDE_CODE_SESSION_ID", None)  # these tests have no session of their own

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "roadmap.json"


def item(ident, duration=1, needs=(), **extra):
    return dict({"id": ident, "title": ident.upper(), "duration": duration, "needs": list(needs)}, **extra)


OVERVIEW = {"headline": "H", "fits": "F", "use_cases": ["U"]}


def doc(*items, **extra):
    return dict({"id": "r", "title": "R", "summary": "S", "overview": OVERVIEW, "items": list(items)}, **extra)


def plan(*items, **extra):
    data = roadmap.schedule(roadmap.validate(doc(*items, **extra)))
    return data, {i["id"]: i for i in data["items"]}


class Base(unittest.TestCase):
    def errors(self, raw, *expected):
        with self.assertRaises(roadmap.RoadmapError) as caught:
            roadmap.schedule(roadmap.validate(raw))
        for text in expected:
            self.assertIn(text, str(caught.exception))


class Scheduling(Base):
    def test_priority_then_impact_then_file_order(self):
        _, by = plan(item("a", priority=2), item("b", priority=1, impact="low"), item("c", priority=1, impact="high"),
                     item("d", priority=1, impact="high"), item("e"))
        self.assertEqual(sorted(by, key=lambda k: by[k]["s"]), ["c", "d", "b", "a", "e"])

    def test_prerequisites_inherit_priority(self):
        _, by = plan(item("share", needs=["accounts"], priority=1), item("mobile", priority=2), item("accounts", priority=3))
        self.assertEqual(sorted(by, key=lambda k: by[k]["s"]), ["accounts", "share", "mobile"])
        self.assertEqual(by["accounts"]["priority"], 3)  # shown as written
        # through a chain, and by impact when the priorities tie
        _, by = plan(item("x", priority=1, impact="low"), item("base"), item("mid", needs=["base"]),
                     item("top", needs=["mid"], priority=1, impact="high"))
        self.assertEqual(sorted(by, key=lambda k: by[k]["s"]), ["base", "mid", "top", "x"])

    def test_capacity_and_lanes(self):
        data, by = plan(item("a", 3), item("b", 2), item("c", 2), capacity=2)
        self.assertEqual([by[k]["s"] for k in "abc"], [0, 0, 2])
        self.assertEqual(by["c"]["lane"], by["b"]["lane"])
        self.assertEqual(data["span"], 4)

    def test_item_takes_the_lane_with_the_smallest_gap(self):
        _, by = plan(item("a", 1), item("b", 3), item("c", 1, ["b"]), capacity=2)
        self.assertEqual(by["c"]["lane"], by["b"]["lane"])

    def test_slack_counts_lane_neighbours(self):
        # b has no dependents, but c follows it in its lane, so both share the same one unit of slack
        _, by = plan(item("a", 5), item("b", 2), item("c", 2), capacity=2)
        self.assertEqual([by[k]["slack"] for k in "abc"], [0, 1, 1])
        _, by = plan(item("a", 2), item("b", 2))
        self.assertEqual([by[k]["critical"] for k in "ab"], [True, True])

    def test_pins(self):
        _, by = plan(item("a", 2, priority=1), item("b", 2, at=4), item("c", 3, priority=9))
        self.assertEqual([by[k]["s"] for k in "abc"], [0, 4, 6])
        self.assertEqual(by["a"]["slack"], 2)

    def test_pin_prerequisite_goes_ahead_of_priority(self):
        _, by = plan(item("big", 3, priority=1), item("dep", 2, priority=5), item("pinned", 1, ["dep"], at=2))
        self.assertEqual([by[k]["s"] for k in ("dep", "pinned", "big")], [0, 2, 3])

    def test_slack_stops_at_a_pinned_successor(self):
        _, by = plan(item("a", 2), item("b", 1, ["a"], at=4), item("long", 10), capacity=2)
        self.assertEqual((by["a"]["slack"], by["b"]["slack"]), (2, 5))

    def test_pin_errors(self):
        self.errors(doc(item("a", 3), item("b", 1, ["a"], at=1)), "items[b].at", "starts before a ends")
        self.errors(doc(item("a", 3, at=0), item("b", 3, at=1)), "items[b].at", "exceeds capacity 1")

    def test_waves(self):
        _, by = plan(item("a"), item("b", needs=["a"]), item("c"), item("d", needs=["b", "c"]))
        self.assertEqual([by[k]["wave"] for k in "abcd"], [1, 2, 1, 3])

    def test_long_chain_does_not_recurse(self):
        chain = [item("i0")] + [item(f"i{n}", needs=[f"i{n - 1}"]) for n in range(1, 300)]
        self.assertEqual(plan(*reversed(chain))[0]["span"], 300)


class Invalid(Base):
    def test_cycle_names_its_path(self):
        raw = doc(item("a", needs=["c"]), item("b", needs=["a"]), item("c", needs=["b"]))
        with self.assertRaises(roadmap.RoadmapError) as caught:
            roadmap.validate(raw)
        path = str(caught.exception).split("cycle: ")[1].split(" needs ")
        self.assertEqual(len(path), 4)
        needs = {i["id"]: i["needs"] for i in raw["items"]}
        for first, second in zip(path, path[1:]):
            self.assertIn(second, needs[first])

    def test_every_problem_is_listed(self):
        self.errors(doc(item("a", 0, ["zz", "zz"]), item("a", goal="nope"), milestones=[{"id": "m", "title": "M", "needs": ["q"]}]),
                    "duration", "unknown item id zz", "duplicate id zz", "duplicate id a", "unknown goal id nope", "unknown item id q")

    def test_types_and_required_fields(self):
        self.errors({"items": [{"id": "a", "duration": True, "impact": "huge"}], "capacity": 0, "lang": "fr", "asks": "x"},
                    "id is required", "title is required", "summary is required", "duration must be", "impact must be", "capacity", "lang", "asks")
        self.errors(doc(), "at least one item")
        self.errors([], "JSON object")
        self.errors(doc(item("a"), start="2027-02-30"), "start must be a date")
        self.errors(doc(item("a", title="\ud800")), "surrogate")
        self.errors(doc(item("a", 2000), item("b", 2000)), "the limit is")

    def test_entries_without_id(self):
        nameless = {"title": "T", "duration": 1}
        self.errors(doc(dict(nameless), dict(nameless)), "items[0].id is required", "items[1].id is required")

    def test_due_needs_a_start(self):
        self.errors(doc(item("a"), milestones=[{"id": "m", "title": "M", "needs": ["a"], "due": "2027-01-01"}]), "needs a start date")

    def test_due_needs_an_item(self):
        self.errors(doc(item("a"), start="2027-01-04", milestones=[{"id": "m", "title": "M", "due": "2027-01-08"}]), "at least one item in needs")


class Overview(Base):
    def test_missing_overview_and_fields(self):
        raw = doc(item("a"))
        del raw["overview"]
        self.errors(raw, "overview is required", "headline", "fits", "use_cases")
        for key in OVERVIEW:
            self.errors(doc(item("a"), overview={k: v for k, v in OVERVIEW.items() if k != key}), f"overview.{key}")
        self.errors(doc(item("a"), overview=dict(OVERVIEW, use_cases=["u"] * 9)), "1 to 8")

    def test_parts_and_links(self):
        parts = [{"id": "p", "label": "P"}, {"id": "q", "label": "Q", "new": True, "why": "W"}]
        filler = [{"id": i, "label": i, "new": True, "why": why} for i, why in (("p", "The plan needs it."), ("q", "the plan  needs it."))]
        self.errors(doc(item("a"), overview=dict(OVERVIEW, why="W", parts=filler, links=[{"from": "p", "to": "q"}])), "same reason as p")
        self.errors(doc(item("a"), overview=dict(OVERVIEW, parts=parts, links=[{"from": "p", "to": "zz"}])), "unknown part id zz")
        self.errors(doc(item("a"), overview=dict(OVERVIEW, links=[{"from": "p", "to": "q"}])), "unknown part id p")
        many = [{"id": str(n), "label": "L"} for n in range(13)]
        self.errors(doc(item("a"), overview=dict(OVERVIEW, parts=many)), "2 to 12")
        self.errors(doc(item("a"), overview=dict(OVERVIEW, parts=parts + parts[:1])), "duplicate id p")
        link = {"from": "p", "to": "q"}
        data = roadmap.validate(doc(item("a"), overview=dict(OVERVIEW, why="W", parts=parts, links=[dict(link, x=1)])))
        self.assertEqual(data["overview"], dict(OVERVIEW, why="W", parts=parts, links=[link]))
        self.errors(doc(item("a"), overview=dict(OVERVIEW, parts=parts, links=[link, link])), "overview.why is required", "repeats an earlier link")
        bad = [{"id": "p", "label": "P"}, dict(parts[1], why=None), dict(parts[1], id="r", changed=True), {"id": "s", "label": "S", "changed": 1}]
        self.errors(doc(item("a"), overview=dict(OVERVIEW, why="W", parts=bad)), "parts[1].why is required",
                    "parts[2].new and changed exclude", "parts[3].changed must be true or false")
        lonely = [*parts, {"id": "r", "label": "R"}]
        for links in ([link], [link, {"from": "p", "to": "r"}]):  # r has no link, or only one to a part the plan does not touch
            self.errors(doc(item("a"), overview=dict(OVERVIEW, why="W", parts=lonely, links=links)), "r has no link to a new or changed part")


class Dates(Base):
    def test_working_days(self):
        data, by = plan(item("a", 5), item("b", 2), start="2027-01-02", unit="day")  # a Saturday
        self.assertEqual((by["a"]["start"], by["a"]["end"]), ("2027-01-04", "2027-01-08"))
        self.assertEqual((by["b"]["start"], by["b"]["end"], data["end"]), ("2027-01-11", "2027-01-12", "2027-01-12"))

    def test_weeks(self):
        _, by = plan(item("a", 2), start="2027-01-04")
        self.assertEqual(by["a"]["end"], "2027-01-15")

    def test_friday_due_is_on_time_and_the_next_item_starts_monday(self):
        data, by = plan(item("a", 3), item("b", 1, ["a"]), start="2027-01-04",
                        milestones=[{"id": "m", "title": "M", "needs": ["a"], "due": "2027-01-22"}])
        self.assertEqual((by["a"]["end"], by["b"]["start"], data["end"]), ("2027-01-22", "2027-01-25", "2027-01-29"))
        self.assertEqual((data["milestones"][0]["date"], data["milestones"][0]["late"]), ("2027-01-22", False))

    def test_weekend_start_never_ends_before_it_starts(self):
        for unit in ("day", "week", "month"):
            for day in ("2027-01-02", "2027-01-03"):
                for one in plan(item("a"), item("b"), start=day, unit=unit)[0]["items"]:
                    self.assertLessEqual(day, one["start"])
                    self.assertLessEqual(one["start"], one["end"])

    def test_month_end(self):
        _, by = plan(item("a"), item("b"), item("c"), start="2027-01-31", unit="month")
        self.assertEqual([(by[k]["start"], by[k]["end"]) for k in "abc"],
                         [("2027-02-01", "2027-02-26"), ("2027-03-01", "2027-03-30"), ("2027-03-31", "2027-04-29")])

    def test_no_start(self):
        data, by = plan(item("a", 2), item("b"), milestones=[{"id": "m", "title": "M", "needs": ["b"]}])
        self.assertEqual((by["b"]["start"], by["b"]["end"], data["end"], data["milestones"][0]["date"]), (2, 2, 2, 2))
        self.assertNotIn("axis", data)

    def test_printed_end_without_start_is_the_report_label(self):
        labels = json.loads(re.search(r"^const LABELS = (.*);$", roadmap.TEMPLATE.read_text(encoding="utf-8"), re.M)[1])
        for lang, names in roadmap.UNIT_NAMES.items():
            self.assertEqual(names, {u: labels[lang][u] for u in names})
        self.assertEqual(roadmap.summary_of(plan(item("a", 12))[0])["end"], "Week 12")
        self.assertEqual(roadmap.summary_of(plan(item("a", 3), lang="es", unit="day")[0])["end"], "Día 3")

    def test_late_milestones(self):
        stones = [{"id": "late", "title": "L", "needs": ["a"], "due": "2027-01-07"},
                  {"id": "ok", "title": "O", "needs": ["a"], "due": "2027-01-08"},
                  {"id": "empty", "title": "E"}]
        data, _ = plan(item("a"), start="2027-01-04", milestones=stones)
        self.assertEqual(roadmap.summary_of(data)["late_milestones"], ["late"])


class Progress(Base):
    def summary(self, *items, **extra):
        return roadmap.summary_of(plan(*items, **extra)[0])

    def test_progress_weighs_duration(self):
        found = self.summary(item("a", 3, status="done"), item("b", 2, status="in-progress"), item("c", 3, status="planned"), item("d", 1))
        self.assertEqual(found["progress"], {"percent_done": 33, "planned": 2, "in-progress": 1, "done": 1})
        self.assertEqual(self.summary(item("a", status="done"))["progress"]["percent_done"], 100)
        self.assertEqual(self.summary(item("a", 1, status="done"), item("b", 7))["progress"]["percent_done"], 13)  # 12.5, rounded as the page does

    def test_doubts(self):
        # week 2 of the plan, on a Wednesday
        dates = {"start": "2027-01-04", "date": "2027-01-13", "capacity": 5}
        self.assertEqual(self.summary(item("a", 2, status="done", at=0), item("b", 2, status="in-progress", at=0), item("c", at=1), **dates).get("doubts"), None)
        found = self.summary(item("late"), item("over", status="in-progress", at=0), item("soon", 3, status="done", at=0),
                             item("ahead", status="in-progress", at=3), item("child", needs=["late"], status="done", at=1), **dates)["doubts"]
        for text in ("child is done, but it needs late", "late is planned, but it starts in the past: if it has not started, set its 'at' to 1",
                     "over is in progress, but its duration is over: it lasts at least 2", "soon is done, but its dates", "ahead is in-progress, but its dates"):
            self.assertEqual(sum(text in one for one in found), 1, (text, found))
        self.assertEqual(len(found), 5)
        self.assertNotIn("doubts", self.summary(item("a")))  # no dates, nothing to compare
        self.assertNotIn("doubts", self.summary(item("a"), start="2027-03-01", date="2027-01-13"))  # not started yet


class Files(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.path = self.folder / "roadmap.json"

    def run_cli(self, command, raw):
        self.path.write_text(json.dumps(raw), encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = roadmap.main([command, str(self.path)])
        return code, out.getvalue(), err.getvalue()

    def data(self, version):
        return json.loads((self.folder / f"v{version}.json").read_text(encoding="utf-8"))

    def test_versions(self):
        stones = [{"id": "m", "title": "M", "needs": ["b"]}]
        first = doc(item("a"), item("b"), item("gone"), start="2027-01-04", milestones=stones)
        for changed in (True, False):
            code, out, _ = self.run_cli("render", first)
            result = json.loads(out)
            self.assertEqual((code, result["version"], result["changed"]), (0, 1, changed))
        self.assertEqual(set(result), {"version", "html", "changed", "agents", "end", "critical", "late_milestones", "progress"})
        second = doc(item("a", 3), item("b"), item("new"), start="2027-01-04", milestones=stones)
        self.assertEqual(json.loads(self.run_cli("render", second)[1])["version"], 2)
        data = self.data(2)
        by = {i["id"]: i for i in data["items"]}
        self.assertEqual(by["a"]["was"], {"duration": 1, "end": "2027-01-08"})
        self.assertEqual(by["b"]["was"], {"start": "2027-01-11", "end": "2027-01-15"})  # moved by a
        self.assertEqual((by["new"]["added"], by["new"]["changed"]), (2, 2))
        self.assertEqual(data["milestones"][0]["was"], {"date": "2027-01-15"})
        self.assertEqual([(r["id"], r["removed"]) for r in data["removed"]], [("gone", 2)])
        self.run_cli("render", dict(second, summary="other"))
        self.assertEqual({i["id"]: i["changed"] for i in self.data(3)["items"]}, {"a": 2, "b": 2, "new": 2})
        self.assertTrue((self.folder / "v3.html").is_file())

    def test_invalid_data_writes_nothing(self):
        code, out, err = self.run_cli("render", doc(item("a", needs=["a"])))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("cycle", err)
        self.assertEqual([p.name for p in self.folder.iterdir()], ["roadmap.json"])

    def test_check_writes_nothing(self):
        code, out, _ = self.run_cli("check", doc(item("a")))
        self.assertEqual((code, json.loads(out)["items"][0]["slack"]), (0, 0))
        self.assertEqual([p.name for p in self.folder.iterdir()], ["roadmap.json"])

    def test_coordinator_report_from_json_and_page(self):
        report = {"id": "R-001", "kind": "delivery", "title": "Sharing </script>", "version": 2, "summary": "S", "asks": [],
                  "items": [{"id": "T-001", "kind": "task", "title": "Sign in", "status": "done", "owner": "sonnet", "was": {"status": "todo"}}],
                  "sections": [{"id": "s", "title": "Shots", "shots": [{"label": "x", "after": "data:image/png;base64,AAAA"}]}]}
        source, page = self.folder / "report.json", self.folder / "v2.html"
        source.write_text(json.dumps(report), encoding="utf-8")
        page.write_text("<script>\nconst TEXT = " + json.dumps(json.dumps(report)).replace("<", "\\u003c") + ";\nconst D = JSON.parse(TEXT);</script>", encoding="utf-8")
        expected = {"id": "R-001", "kind": "delivery", "title": "Sharing </script>", "version": 2, "summary": "S",
                    "items": [{"id": "T-001", "kind": "task", "title": "Sign in", "status": "done"}]}
        for path in (source, page):
            self.assertEqual(roadmap.read_report(path), expected)
        for name, text in (("other.html", "<p>hello</p>"), ("other.json", json.dumps(doc(item("a")))), ("list.json", "[]")):
            (self.folder / name).write_text(text, encoding="utf-8")
            with self.assertRaisesRegex(roadmap.RoadmapError, "not a coordinator report"):
                roadmap.read_report(self.folder / name)

    def test_coordinator_page_is_still_readable(self):
        """Both skills live in this repository: a change in the coordinator's page that breaks the reading must fail here."""
        template = Path(__file__).resolve().parents[2] / "coordinator" / "assets" / "report.html"
        if not template.is_file():
            self.skipTest("coordinator is not beside this skill")
        self.assertRegex(template.read_text(encoding="utf-8"), r"(?m)^const TEXT = /\*REPORT_DATA\*/null;$")

    def test_symlinked_version_file_is_refused(self):
        target = self.folder / "target.txt"
        target.write_text("keep", encoding="utf-8")
        (self.folder / "v1.html").symlink_to(target)
        code, _, err = self.run_cli("render", doc(item("a")))
        self.assertEqual((code, target.read_text(encoding="utf-8")), (2, "keep"))
        self.assertIn("symbolic link", err)

    def test_foreign_version_file_is_refused(self):
        (self.folder / "v1.json").write_text('{"hash": "", "versions": [], "items": []}', encoding="utf-8")
        code, _, err = self.run_cli("render", doc(item("a")))
        self.assertEqual(code, 2)
        self.assertIn("not a roadmap version", err)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_template_escapes_markup(self):
        source = re.search(r"^function esc\(.*?^}", roadmap.TEMPLATE.read_text(encoding="utf-8"), re.M | re.S)[0]
        script = source + "\nprocess.stdout.write(esc(`<a b=\"'&\">`))"
        out = subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True).stdout
        self.assertEqual(out, "&lt;a b=&quot;&#39;&amp;&quot;&gt;")

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_highlight_covers_prerequisites_and_dependents(self):
        template = roadmap.TEMPLATE.read_text(encoding="utf-8")
        parts = [re.search(pattern, template, re.M | re.S)[0] for pattern in
                 (r"^const AFTER = [^\n]*", r"^function reach\(.*?^}", r"^function highlight\(.*?^}")]
        stubs = """
            const ITEMS = [{id: "a"}, {id: "b", needs: ["a"]}, {id: "c", needs: ["b"]}, {id: "d"}], STONES = [];
            const BY_ID = new Map(ITEMS.map(i => [i.id, i])), on = [];
            const list = {toggle() {}}, document = {getElementById: () => ({classList: list})};
            const $$ = s => s === "[data-id]" ? ITEMS.map(i => ({dataset: {id: i.id}, classList: {toggle: (c, v) => c === "on" && v && on.push(i.id)}})) : [];
            let lit;
        """
        script = "\n".join([stubs, *parts, 'highlight("b"); process.stdout.write(on.join())'])
        out = subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True).stdout
        self.assertEqual(out, "a,b,c")

    def test_script_breaking_text(self):
        evil = "</script><!--<script>alert(1)</script>\u2028__ROADMAP_TITLE__ /*ROADMAP_DATA*/null"
        self.assertEqual(self.run_cli("render", doc(item("a", title=evil), title=evil, summary=evil))[0], 0)
        page = (self.folder / "v1.html").read_text(encoding="utf-8")
        self.assertEqual((page.count("</script>"), page.count("<script"), page.count("<!--")), (1, 1, 1))
        payload = re.search(r"^const TEXT = (.*);$", page, re.M)[1]
        self.assertEqual(json.loads(json.loads(payload))["items"][0]["title"], evil)
        self.assertIn("<title>&lt;/script&gt;", page)

    def test_overview_reaches_the_page(self):
        overview = dict(OVERVIEW, headline="<script>alert(1)</script>")
        self.assertEqual(self.run_cli("render", doc(item("a"), overview=overview))[0], 0)
        page = (self.folder / "v1.html").read_text(encoding="utf-8")
        self.assertEqual(page.count("<script"), 1)
        payload = re.search(r"^const TEXT = (.*);$", page, re.M)[1]
        self.assertEqual(json.loads(json.loads(payload))["overview"], overview)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_overview_markup_is_escaped_and_cycles_draw(self):
        template = roadmap.TEMPLATE.read_text(encoding="utf-8")
        source = [re.search(pattern, template, re.M | re.S)[0] for pattern in
                  (r"^function esc\(.*?^}", r"^const fmt = [^\n]*", r"^const prose = [^\n]*", r"^const MARKS = [^\n]*", r"^function readMap\(.*?^}",
                   r"^const MAP = [^\n]*", r"^function whyMap\(.*?^}", r"^function overviewBand\(.*?^}")]
        evil = "<script>x</script>"
        overview = {"headline": evil, "fits": evil, "use_cases": [evil], "why": evil,
                    "parts": [{"id": "p", "label": evil, "note": evil, "new": True, "why": evil}, {"id": "q", "label": "Q"}],
                    "links": [{"from": "p", "to": "q", "label": evil}, {"from": "q", "to": "p"}]}
        script = "\n".join([f"const DATA = {{overview: {json.dumps(overview)}}}, T = {{}}, band = (i, t, c) => c, panel = (t, c) => c;", *source,
                             "process.stdout.write(overviewBand() + JSON.stringify(MAP.edges.map(e => e.back)))"])
        out = subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True).stdout
        self.assertNotIn("<script", out)
        self.assertIn("&lt;script&gt;", out)
        self.assertTrue(out.endswith("[false,true]"))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_overview_columns_show_series_and_parallel(self):
        template = roadmap.TEMPLATE.read_text(encoding="utf-8")
        source = [re.search(pattern, template, re.M | re.S)[0] for pattern in (r"^const MARKS = [^\n]*", r"^function readMap\(.*?^}", r"^function mapColumns\(.*?^}")]
        ends = "ask-gate gate-b1 gate-b2 gate-b3 b1-store b2-store b3-store store-gate ask-store side-store"
        overview = {"parts": [{"id": i} for i in ("store", "b1", "b2", "b3", "gate", "ask", "side")], "links": [dict(zip(("from", "to"), e.split("-"))) for e in ends.split()]}
        script = "\n".join(["const T = {};", *source, f"""const map = readMap({json.dumps(overview)});
            const columns = perColumn => mapColumns(map, perColumn).cols.map(col => col.filter(i => i.n).map(i => i.n.id).sort().join());
            process.stdout.write(JSON.stringify([columns(6), columns(2), map.edges.filter(e => e.back).map(e => e.a.id + e.b.id)]))"""])
        out = json.loads(subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True).stdout)
        self.assertEqual(out[0], ["ask", "gate", "b1,b2,b3,side", "store"])
        self.assertTrue(all(len(col.split(",")) <= 2 for col in out[1]) and out[1][-1] == "store", out[1])  # at most two side by side, with every part still after what leads to it
        self.assertEqual(out[2], ["storegate"])

    def test_both_languages(self):
        template = roadmap.TEMPLATE.read_text(encoding="utf-8")
        labels = json.loads(re.search(r"^const LABELS = (.*);$", template, re.M)[1])
        self.assertEqual(set(labels["en"]), set(labels["es"]))
        used = set(re.findall(r"\bT\.(\w+)", template))
        self.assertLessEqual(used, set(labels["en"]))
        for version, lang in enumerate(("en", "es"), 1):
            self.run_cli("render", doc(item("a"), lang=lang))
            self.assertIn(f'<html lang="{lang}">', (self.folder / f"v{version}.html").read_text(encoding="utf-8"))

    def test_agents_reach_the_page_and_a_wrong_link_is_refused(self):
        found = {"agents": [{"id": "main", "name": "Roadmap Planner", "kind": "coordinator"}, {"id": "s1", "name": "Code", "kind": "scout", "parent": "main"}]}
        self.assertEqual(self.run_cli("render", doc(item("a"), agents=found))[0], 0)
        self.assertEqual(json.loads((self.folder / "v1.json").read_text(encoding="utf-8"))["agents"], found)
        found["agents"][1]["parent"] = "nobody"
        with self.assertRaisesRegex(roadmap.RoadmapError, "'parent' is not the id of an agent"):
            roadmap.validate(doc(item("a"), agents=found))

    def test_agents_view_has_the_same_words_in_both_languages(self):
        block = re.search(r"^const AGENT_WORDS = \{\n  en: \{(.*?)\},\n  es: \{(.*?)\}\};", roadmap.TEMPLATE.read_text(encoding="utf-8"), re.M | re.S)
        en, es = (set(re.findall(r"(?:^|, |\n\s+)(\w+): (?=[\"(])", part)) for part in block.groups())
        self.assertGreater(len(en), 40)
        self.assertEqual(en, es)

    def test_template_loads_nothing(self):
        template = roadmap.TEMPLATE.read_text(encoding="utf-8")
        self.assertNotRegex(template, r"https?://|<script src|@import|url\((?!#|data:font/)")

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_template_script_parses(self):
        script = re.search(r"<script>(.*)</script>", roadmap.TEMPLATE.read_text(encoding="utf-8"), re.S)[1]
        path = self.folder / "page.js"
        path.write_text(script, encoding="utf-8")
        subprocess.run(["node", "--check", str(path)], check=True)

    def test_example(self):
        data = roadmap.computed(EXAMPLE)[1]
        self.assertEqual(roadmap.summary_of(data)["late_milestones"], ["m-beta"])
        self.assertEqual((len(data["items"]), len(data["milestones"]), data["capacity"]), (12, 4, 2))


if __name__ == "__main__":
    unittest.main()
