"""Tests for report.py: version stamps are the part a reader relies on without checking."""
import json
import os
import re
import struct
import tempfile
import threading
import time
import tracemalloc
import unittest
import unittest.mock
import zlib
from pathlib import Path

import report


def png(grey):
    """A real 1x1 greyscale PNG."""
    chunks = (b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0)), (b"IDAT", zlib.compress(bytes([0, grey]))), (b"IEND", b"")
    return b"\x89PNG\r\n\x1a\n" + b"".join(struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body)) for name, body in chunks)


def jpeg():
    """A real 1x1 greyscale JPEG: flat quantisation, one-code Huffman tables, one block of zeros."""
    def segment(marker, body):
        return bytes([0xFF, marker]) + struct.pack(">H", len(body) + 2) + body
    one_code = bytes([1] + [0] * 15 + [0])
    return (b"\xff\xd8" + segment(0xDB, b"\0" + b"\1" * 64) + segment(0xC0, struct.pack(">BHHB", 8, 1, 1, 1) + b"\1\x11\0")
            + segment(0xC4, b"\0" + one_code) + segment(0xC4, b"\x10" + one_code) + segment(0xDA, b"\1\1\0\0\x3f\0") + b"\x3f\xff\xd9")


PNG, OTHER_PNG, JPEG = png(0), png(255), jpeg()


def base_report():
    """A minimal valid delivery report."""
    return {"id": "R-001", "kind": "delivery", "title": "Notes module", "summary": "Done.",
            "stats": [{"label": "Coverage", "value": "86%"}],
            "items": [{"id": "T-001", "title": "Note sharing", "priority": 2, "impact": "high", "status": "done"},
                      {"id": "T-002", "title": "Sync", "priority": 1, "impact": "low", "status": "doing"}],
            "sections": [{"id": "s-flow", "title": "Flow", "mermaid": "graph LR; A-->B"}]}


def why_map():
    """A small Why Map: two lanes, one box of each state, and one line back."""
    return {"why": "Anyone with the link could read a private note.", "lanes": ["API", "Store"],
            "nodes": [{"id": "ask", "title": "Open a link", "lane": "API"},
                      {"id": "check", "title": "Check the owner", "note": "before reading", "lane": "API", "state": "added", "why": "Nothing checked it."},
                      {"id": "read", "title": "Read the note", "lane": "Store", "state": "changed", "why": "It now needs the owner."},
                      {"id": "cache", "title": "Public cache", "lane": "Store", "state": "removed", "why": "It kept private notes."}],
            "edges": [{"from": "ask", "to": "check", "label": "each time"}, {"from": "check", "to": "read", "label": "owner"},
                      {"from": "ask", "to": "cache"}, {"from": "read", "to": "ask", "label": "note"}]}


class WhyMapTest(unittest.TestCase):
    def errors(self, **changes):
        return "; ".join(report.why_map_errors("s", {**why_map(), **changes}))

    def test_a_valid_map_passes_and_a_malformed_one_says_what_to_fix(self):
        self.assertEqual(self.errors(), "")
        nodes, edges = why_map()["nodes"], why_map()["edges"]
        for changes, message in (
                ({"why": " "}, "missing 'why'"),
                ({"lanes": "API"}, "needs 'lanes'"),
                ({"lanes": ["API", "Store", "Web"]}, "lane 'Web' has no node"),
                ({"lanes": ["API"]}, "nodes[2] lane must be one of"),
                ({"nodes": [{**nodes[0], "title": 5}]}, "must be text"),
                ({"nodes": [*nodes, nodes[0]]}, "must not repeat"),
                ({"nodes": [nodes[0], {**nodes[1], "why": ""}, *nodes[2:]]}, "nodes[1] is added, so it needs 'why'"),
                ({"nodes": [{**nodes[0], "state": "new"}, *nodes[1:]]}, "nodes[0] state must be one of"),
                ({"nodes": [{**node, "state": "same"} for node in nodes]}, "no node is added"),
                ({"nodes": [{**nodes[1], "id": str(i)} for i in range(13)]}, "at most 12 nodes; got 13"),
                ({"edges": [{"from": "ask", "to": "nowhere"}]}, "edges[0] must join two different nodes"),
                ({"edges": [{"from": "ask", "to": "ask"}]}, "edges[0] must join two different nodes"),
                ({"edges": [{**edges[0], "state": "new"}]}, "edges[0] state must be one of"),
                ({"edges": [edges[0], edges[0]]}, "merge their labels")):
            with self.subTest(message=message):
                self.assertIn(message, self.errors(**changes))
        self.assertIn("must be an object", report.why_map_errors("s", None)[0])

    def test_a_delivery_with_finished_tasks_and_no_map_is_warned_about(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "report.json"
            for change, warned in (({}, True), ({"kind": "proposal"}, False), ({"items": []}, False),
                                   ({"sections": [{"id": "s", "title": "Why", "why_map": why_map()}]}, False)):
                path.write_text(json.dumps({**base_report(), **change}), encoding="utf-8")
                self.assertEqual("Why Map" in report.render(path).get("warning", ""), warned, change)


class RenderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.path = self.dir / "report.json"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, data):
        self.path.write_text(json.dumps(data), encoding="utf-8")
        result = report.render(self.path)
        return result, json.loads(Path(result["json"]).read_text(encoding="utf-8"))

    def test_who_worked_is_kept_out_of_the_figures(self):
        data = base_report()
        data["items"][0].update(owner="codex", reviewer="opus")
        data["items"][1].update(owner="Sonnet", reviewer="gemini/pro")
        made = self.write(data)[1]
        self.assertEqual([s["label"] for s in made["stats"]], ["Coverage"])
        self.assertEqual(made["providers"], "claude (opus, sonnet), codex, gemini (pro)")

    def test_a_providers_stat_of_an_older_version_is_not_reported_as_removed(self):
        old = {**base_report(), "version": 1, "stats": [{"id": "Providers used", "label": "Providers used", "value": "codex"}]}
        self.assertEqual(report.build(base_report(), old, Path("."), "2026-01-01")["removed"], [])

    def test_agents_file_beside_the_report_is_read_and_checked(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            (folder / "report.json").write_text(json.dumps(base_report()), encoding="utf-8")
            self.assertIn("agents.json", report.render(folder / "report.json")["warning"])
            found = {"agents": [{"id": "a", "name": "coordinator", "kind": "coordinator"}]}
            (folder / "agents.json").write_text(json.dumps(found), encoding="utf-8")
            self.assertEqual(json.loads(Path(report.render(folder / "report.json")["json"]).read_text(encoding="utf-8"))["agents"], found)
            found["agents"][0].update(parent="x", kind="boss", tokens="many", task="T-9", **{"from": ["y"]})
            (folder / "agents.json").write_text(json.dumps(found), encoding="utf-8")
            with self.assertRaises(report.ReportError) as caught:
                report.render(folder / "report.json")
            for word in ("'parent'", "kind must be", "'tokens'", "'task'", "'from'"):
                self.assertIn(word, str(caught.exception))
    def test_first_render_is_version_one_with_all_entries_added_in_v1(self):
        result, data = self.write(base_report())
        self.assertEqual(result["version"], 1)
        self.assertEqual([(i["added"], i["changed"]) for i in data["items"]], [(1, 1)] * 2)
        self.assertTrue(Path(result["html"]).is_file())

    def test_items_sorted_by_priority_then_impact(self):
        _, data = self.write(base_report())
        self.assertEqual([i["id"] for i in data["items"]], ["T-002", "T-001"])

    def test_new_item_is_marked_added_in_v2_and_old_items_keep_v1(self):
        self.write(base_report())
        second = base_report()
        second["items"].append({"id": "G-031", "title": "Rate limit", "kind": "gap", "priority": 3})
        result, data = self.write(second)
        stamps = {i["id"]: (i["added"], i["changed"]) for i in data["items"]}
        self.assertEqual(result["version"], 2)
        self.assertEqual(stamps, {"T-001": (1, 1), "T-002": (1, 1), "G-031": (2, 2)})

    def test_changed_item_keeps_added_and_records_old_value(self):
        self.write(base_report())
        second = base_report()
        second["items"][1]["status"] = "done"
        _, data = self.write(second)
        item = next(i for i in data["items"] if i["id"] == "T-002")
        self.assertEqual((item["added"], item["changed"]), (1, 2))
        self.assertEqual(item["was"], {"status": "doing"})

    def test_stamps_survive_a_third_version(self):
        self.write(base_report())
        second = base_report()
        second["items"].append({"id": "G-031", "title": "Rate limit", "kind": "gap"})
        self.write(second)
        third = json.loads(json.dumps(second))
        third["stats"][0]["value"] = "93%"
        result, data = self.write(third)
        self.assertEqual(result["version"], 3)
        self.assertEqual(next(i for i in data["items"] if i["id"] == "G-031")["added"], 2)
        self.assertEqual(data["stats"][0]["changed"], 3)
        self.assertEqual(data["stats"][0]["was"], {"value": "86%"})

    def test_removed_item_is_listed_with_the_version_that_dropped_it(self):
        self.write(base_report())
        second = base_report()
        second["items"] = second["items"][:1]
        _, data = self.write(second)
        self.assertEqual(data["removed"], [{"id": "T-002", "title": "Sync", "list": "items", "removed": 2}])

    def test_identical_input_does_not_create_a_new_version(self):
        self.write(base_report())
        result, _ = self.write(base_report())
        self.assertEqual(result["version"], 1)
        self.assertTrue(result["unchanged"])

    def test_screenshots_are_embedded_and_a_changed_image_is_a_change(self):
        (self.dir / "a.png").write_bytes(PNG)
        data_in = base_report()
        data_in["sections"].append({"id": "s-ui", "title": "Screen",
                                    "shots": [{"label": "List", "before": "a.png", "after": "a.png"}]})
        _, data = self.write(data_in)
        self.assertTrue(data["sections"][1]["shots"][0]["after"].startswith("data:image/png;base64,"))
        (self.dir / "a.png").write_bytes(OTHER_PNG)
        result, data = self.write(data_in)
        self.assertEqual(result["version"], 2)
        self.assertEqual(data["sections"][1]["changed"], 2)

    def test_changed_section_keeps_its_old_text_diagram_and_chart_but_only_names_old_screenshots(self):
        for name, image in {"a.png": PNG, "b.png": OTHER_PNG}.items():
            (self.dir / name).write_bytes(image)
        chart = {"type": "bar", "labels": ["a"], "series": [{"values": [1]}]}
        old = {"id": "s-ui", "title": "Screen", "text": "long " * 100, "mermaid": "graph LR; A-->B", "chart": chart,
               "shots": [{"label": "List", "before": "a.png", "after": "a.png"}, {"label": "List", "after": "a.png"}, {"after": "a.png"}]}
        new = {"id": "s-ui", "title": "Screen", "text": "short", "mermaid": "graph LR; A-->C", "chart": {**chart, "labels": ["b"]},
               "shots": [{"label": "List", "before": "a.png", "after": "b.png"}, {"label": "List", "after": "a.png"}]}
        self.write({**base_report(), "sections": [old]})
        section = self.write({**base_report(), "sections": [new]})[1]["sections"][0]
        self.assertEqual(section["was"], {"text": old["text"], "mermaid": old["mermaid"], "chart": chart,
                                          "shots": {"replaced": ["List, after"], "removed": ["screenshot, after"]}})
        self.assertEqual(self.write({**base_report(), "sections": [{**new, "shots": old["shots"][:1] + new["shots"][1:]}]})[1]["sections"][0]["was"],
                         {"shots": {"replaced": ["List, after"]}})

    def test_a_version_stored_before_previous_values_were_complete_still_renders(self):
        result, stored = self.write(base_report())
        for name in report.STAMPED_LISTS:
            stored[name] = [{k: v for k, v in entry.items() if k not in ("was", "changes")} for entry in stored[name]]
        del stored["field_was"]
        Path(result["json"]).write_text(json.dumps(stored), encoding="utf-8")
        self.assertTrue(self.write(base_report())[0]["unchanged"])
        second = base_report()
        second["sections"][0]["mermaid"] = "graph LR; A-->C"
        section = self.write(second)[1]["sections"][0]
        self.assertEqual((section["added"], section["changed"], section["was"]), (1, 2, {"mermaid": "graph LR; A-->B"}))

    def test_a_chart_with_more_series_than_colours_is_rejected(self):
        data = base_report()
        data["sections"][0]["chart"] = {"type": "bar", "labels": ["a"], "series": [{"values": [1]}] * 4}
        report.validate(data)
        data["sections"][0]["chart"]["series"] = [{"values": [1]}] * 5
        with self.assertRaisesRegex(report.ReportError, "chart in section s-flow: at most 4 series"):
            report.validate(data)

    def test_missing_screenshot_is_an_error(self):
        data_in = base_report()
        data_in["sections"].append({"id": "s-ui", "title": "Screen", "shots": [{"after": "nope.png"}]})
        self.path.write_text(json.dumps(data_in), encoding="utf-8")
        with self.assertRaises(report.ReportError):
            report.render(self.path)

    def test_validation_lists_every_problem(self):
        bad = {"id": "R-1", "kind": "memo", "items": [{"id": "T-1"}, {"id": "T-1", "title": "x"}]}
        with self.assertRaises(report.ReportError) as caught:
            report.validate(bad)
        message = str(caught.exception)
        for expected in ("missing 'title'", "missing 'summary'", "kind must be", "duplicate id T-1"):
            self.assertIn(expected, message)

    def test_html_cannot_be_broken_by_script_close_in_data(self):
        data_in = base_report()
        data_in["summary"] = "</script><script>alert(1)</script>"
        result, _ = self.write(data_in)
        page = Path(result["html"]).read_text(encoding="utf-8")
        self.assertNotIn("</script><script>alert(1)", page)

    def test_comment_open_in_data_is_escaped_too(self):
        data_in = base_report()
        data_in["summary"] = "<!-- and <script>"
        result, _ = self.write(data_in)
        self.assertNotIn("<!-- and", Path(result["html"]).read_text(encoding="utf-8"))

    def test_bad_vocabulary_and_chart_shape_are_rejected(self):
        bad = base_report()
        bad["items"][0].update({"priority": "1", "impact": "High", "status": "finished"})
        bad["sections"].append({"id": "s-c", "title": "C", "chart": {"type": "line", "labels": ["a", "b"],
                                                                     "series": [{"name": "x", "values": [1]}]}})
        with self.assertRaises(report.ReportError) as caught:
            report.validate(bad)
        for expected in ("priority must be a number", "impact must be", "status must be", "needs 2 numeric values"):
            self.assertIn(expected, str(caught.exception))

    def test_summary_and_asks_changes_are_recorded(self):
        self.write(base_report())
        second = base_report()
        second["summary"] = "Done, with one gap deferred."
        _, data = self.write(second)
        self.assertEqual(data["field_changes"], {"summary": [2]})

    def test_previous_summary_and_asks_are_kept_once(self):
        asks = ["Approve the canary rollout on Monday", "Pick a vendor", "Keep the flag"]
        first = self.write({**base_report(), "asks": asks})[1]
        self.assertEqual(first["field_was"], {})
        second = self.write({**base_report(), "summary": "Two.", "asks": ["Keep the flag", "Approve the canary rollout on Tuesday", "Buy more disk"]})[1]
        wording = {"added": ["Buy more disk"], "removed": ["Pick a vendor"], "reworded": [[asks[0], "Approve the canary rollout on Tuesday"]]}
        self.assertEqual(second["field_was"], {"summary": "Done.", "asks": wording})
        third = self.write({**base_report(), "summary": "Three.", "asks": second["asks"]})[1]
        self.assertEqual(third["field_was"], {"summary": "Two.", "asks": wording})
        self.assertEqual(self.write({**base_report(), "summary": "Three.", "asks": second["asks"][::-1]})[1]["field_was"]["asks"], {})

    def test_a_repeated_ask_that_goes_or_comes_is_a_difference(self):
        self.assertEqual(report.asks_diff(["A"], ["A", "A"]), {"removed": ["A"]})
        self.assertEqual(report.asks_diff(["A", "A"], ["A"]), {"added": ["A"]})

    def test_a_long_ask_with_a_moved_clause_is_reworded(self):
        clause = "if the error rate stays under one percent for a full day, "
        start, end = "Approve turning the new checkout flow on for ten percent of customers in Europe, ", (
            "starting on Monday at nine, with the old flow kept ready behind the flag so that support can switch any merchant back within five minutes.")
        old, new = start + clause + end, clause + start + end
        self.assertGreater(len(old), 200)
        self.assertEqual(report.asks_diff([new], [old]), {"reworded": [[old, new]]})

    def test_missing_and_empty_asks_are_the_same(self):
        self.write(base_report())
        data = self.write({**base_report(), "asks": []})[1]
        self.assertEqual((data["version"], data["field_changes"], data["field_was"]), (1, {}, {}))
        self.assertEqual(self.write({**base_report(), "asks": None})[1]["version"], 1)

    def test_a_report_stored_with_an_empty_asks_list_is_still_unchanged(self):
        result, stored = self.write(base_report())
        plain = {k: v for k, v in stored.items() if k in base_report()}
        plain = {**plain, **{name: [{k: v for k, v in one.items() if k not in report.STAMP_KEYS} for one in stored[name]] for name in report.STAMPED_LISTS}}
        self.assertEqual(report.fingerprint(plain), stored["source_hash"])
        for empty in ([], None):
            Path(result["json"]).write_text(json.dumps({**stored, "asks": empty, "source_hash": report.fingerprint({**plain, "asks": empty})}), encoding="utf-8")
            self.assertTrue(self.write(base_report())[0]["unchanged"])

    def test_asks_must_be_strings(self):
        for asks in ([{}], ["fine", 3], "one string", {"a": 1}):
            with self.subTest(asks=asks), self.assertRaisesRegex(report.ReportError, "'asks' must be a list of strings"):
                report.validate({**base_report(), "asks": asks})

    def test_a_too_long_ask_and_a_too_large_chart_are_refused(self):
        report.validate({**base_report(), "asks": ["x" * 5000]})
        with self.assertRaisesRegex(report.ReportError, r"asks\[1\] has 5001 characters; at most 5000"):
            report.validate({**base_report(), "asks": ["fine", "x" * 5001]})
        for labels, series, error in (500, 2, None), (501, 2, "at most 1000 points .* got 1002"), (1001, 1, "at most 1000 points .* got 1001"):
            chart = {"type": "bar", "labels": list(range(labels)), "series": [{"values": [1] * labels}] * series}
            with self.subTest(labels=labels, series=series):
                self.assertRegex("; ".join(report.chart_errors("s", chart)), error or "^$")

    def test_every_slightly_reworded_ask_is_paired(self):
        old = [f"Approve the rollout of {name} to every customer in Europe" for name in
               ("search", "billing", "exports", "sharing", "comments", "offline", "webhooks", "themes", "backups", "invites", "reports", "alerts")]
        new = [ask + " on Monday" for ask in old]
        diff = report.asks_diff(new, old)
        self.assertEqual((list(diff), sorted(diff["reworded"])), (["reworded"], sorted(map(list, zip(old, new)))))

    def test_too_many_or_huge_asks_are_listed_as_uncompared_in_bounded_time_and_memory(self):
        many = [f"ask number {n}" for n in range(10000)]
        lookalikes = ["ab" * 500 + str(n) for n in range(60)]
        for name, old, new in (("many", many, [ask + "?" for ask in many]), ("huge", ["a" * 50000], ["a" * 49999 + "b"]),
                               ("slow to compare", lookalikes, ["ba" * 500 + str(n) for n in range(60)])):
            with self.subTest(name):
                started = time.monotonic()
                diff = report.asks_diff(new, old)
                self.assertLess(time.monotonic() - started, 20)
                self.assertIs(diff["uncompared"], True)
                self.assertEqual((len(diff["added"]), len(diff["removed"])), (len(new) - len(diff.get("reworded", [])),) * 2)
        many = many[:2000]
        tracemalloc.start()
        self.addCleanup(tracemalloc.stop)
        big = "x" * 1_000_000
        for old in ([], ["short"], [big + "y"]):
            report.asks_diff([big], old)
        self.assertLess(tracemalloc.get_traced_memory()[1], 5_000_000)
        with unittest.mock.patch.object(report, "ASK_WORK_MAX", 1_000_000):
            report.asks_diff([ask + "?" for ask in many], many)
        self.assertLess(tracemalloc.get_traced_memory()[1], 20_000_000)

    def test_asks_too_different_in_length_cost_almost_nothing(self):
        self.assertEqual(report.asks_diff(["a" * 100_000], ["a"]), {"added": ["a" * 100_000], "removed": ["a"]})
    def test_old_reports_with_odd_asks_still_load(self):
        result, stored = self.write({**base_report(), "asks": ["A"]})
        Path(result["json"]).write_text(json.dumps({**stored, "asks": [{"q": 1}]}), encoding="utf-8")
        self.assertEqual(self.write({**base_report(), "asks": ["B"], "summary": "New."})[1]["version"], 2)

    def shot_error(self, path, pattern):
        data = {**base_report(), "sections": [{"id": "s-ui", "title": "Screen", "shots": [{"label": "ok"}, {"after": path}]}]}
        self.path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(report.ReportError, r"section s-ui shots\[1\] after: .*" + pattern):
            report.render(self.path)
        self.assertEqual(list(self.dir.glob("v*")), [])

    def test_screenshots_must_be_images_inside_the_report_folder(self):
        with tempfile.TemporaryDirectory() as other:
            secret = Path(other) / "secret.png"
            secret.write_bytes(PNG)
            (self.dir / "link.png").symlink_to(secret)
            (self.dir / "folder").symlink_to(other)
            for path in (os.path.relpath(secret, self.dir), str(secret), "link.png", "folder/secret.png"):
                with self.subTest(path=path):
                    self.shot_error(path, "outside the report's folder")
        (self.dir / "secrets.env").write_text("TOKEN=1", encoding="utf-8")
        self.shot_error("secrets.env", "not a complete PNG or JPEG")
        self.shot_error("report.json", "not a complete PNG or JPEG")
        for path in ("https://example.invalid/pixel", "nope.png", "a\0b", "x" * 5000):
            with self.subTest(path=path[:40]):
                self.shot_error(path, "not found")
        for path in ("data:image/svg+xml,<svg/>", {"length": 1}, 7):
            with self.subTest(path=path):
                self.shot_error(path, "must be the path")

    def test_a_link_that_stays_inside_and_a_jpeg_are_fine(self):
        (self.dir / "a.dat").write_bytes(JPEG)
        (self.dir / "link.png").symlink_to(self.dir / "a.dat")
        data = self.write({**base_report(), "sections": [{"id": "s", "title": "S", "shots": [{"after": "link.png", "before": str(self.dir / "a.dat")}]}]})[1]
        self.assertEqual({v[:23] for v in data["sections"][0]["shots"][0].values()}, {"data:image/jpeg;base64,"})

    def test_cut_off_or_made_up_images_are_refused(self):
        frame = JPEG.index(b"\xff\xc0")
        for name, content in {"jpeg start only": b"\xff\xd8\xff\xe0", "jpeg without end": JPEG[:-2], "jpeg without frame": JPEG[:frame] + b"\xff\xd9",
                              "text after a jpeg start": b"\xff\xd8\xffTOKEN=1", "png signature only": PNG[:8], "png without end": PNG[:-12],
                              "png with a broken header": PNG[:20] + b"\7" + PNG[21:], "empty": b""}.items():
            with self.subTest(name):
                (self.dir / "bad.png").write_bytes(content)
                self.shot_error("bad.png", "not a complete PNG or JPEG")

    def test_a_folder_a_pipe_and_a_too_large_file_are_refused(self):
        self.shot_error(".", "not a regular file")
        if hasattr(os, "mkfifo"):
            os.mkfifo(self.dir / "pipe.png")
            writer = os.open(self.dir / "pipe.png", os.O_RDWR | os.O_NONBLOCK)  # so that a reader gets an answer instead of hanging the test
            os.write(writer, PNG)
            threading.Timer(1, os.close, [writer]).start()
            self.shot_error("pipe.png", "not a regular file")
        with (self.dir / "big.png").open("wb") as big:
            big.write(PNG)
            big.truncate(report.SHOT_BYTES_MAX + 1)
        self.shot_error("big.png", "larger than 20 MB")

    def test_a_null_priority_sorts_last_like_a_missing_one(self):
        items = [{"id": "N", "title": "Null", "priority": None}, {"id": "M", "title": "Missing"}, {"id": "P", "title": "Numbered", "priority": 1000001}]
        data = self.write({**base_report(), "items": items})[1]
        self.assertEqual([item["id"] for item in data["items"]], ["P", "N", "M"])

    def test_a_chart_outside_a_section_is_rejected_and_a_malformed_old_one_is_not_kept(self):
        chart = {"type": "bar", "labels": ["a"], "series": [{"values": [1]}]}
        for name, entry in (("items", {"id": "T", "title": "t"}), ("stats", {"label": "l"})):
            for bad in (chart, {}):
                with self.subTest(name=name, chart=bad), self.assertRaisesRegex(report.ReportError, rf"{name}\[0\]: a chart belongs in a section"):
                    report.validate({**base_report(), name: [{**entry, "chart": bad}]})
        for bad in ({}, "oops", 7, True, None, []):
            self.assertEqual(report.previous_values({"id": "T"}, {"id": "T", "chart": bad}), {})
        self.assertEqual(report.previous_values({"id": "T"}, {"id": "T", "chart": chart}), {"chart": chart})

    def test_shapes_the_page_cannot_show_are_rejected(self):
        for changes, message in ({"title": {"a": 1}}, "'title' must be text"), ({"items": {}}, "'items' must be a list"), ({"stats": ["x"]}, "'stats' must be a list"), \
                ({"items": [{"id": "T", "title": "t", "owner": ["a"]}]}, r"items\[0\] 'owner' must be text"), \
                ({"sections": [{"id": "s", "title": "s", "shots": {"after": "x"}}]}, r"sections\[0\] 'shots' must be a list"), \
                ({"sections": [{"id": "s", "title": "s", "chart": {"type": "bar", "labels": [{}], "series": [{"values": [1]}]}}]}, "labels and series names must be text"), \
                ({"sections": [{"id": "s", "title": "s", "chart": {"type": "bar", "labels": ["a"], "series": [{"values": [float("nan")]}]}}]}, "needs 1 numeric values"):
            with self.subTest(changes=changes), self.assertRaisesRegex(report.ReportError, message):
                report.validate({**base_report(), **changes})
        with self.assertRaisesRegex(report.ReportError, "must be a JSON object"):
            report.validate([])

    def test_broken_unicode_is_an_error_that_names_the_field_and_writes_nothing(self):
        item, section = base_report()["items"][0], base_report()["sections"][0]
        for changes, field in (({"title": "a\ud800"}, "title"), ({"asks": ["fine", "\udfff"]}, r"asks\[1\]"), ({"items": [{**item, "note": "\ud800"}]}, r"items\[0\]\.note"),
                               ({"sections": [{**section, "chart": {"type": "bar", "labels": ["\ud800"], "series": [{"values": [1]}]}}]}, r"sections\[0\]\.chart\.labels\[0\]"),
                               ({"extra": {"\ud800": 1}}, "extra")):
            with self.subTest(field=field):
                self.path.write_text(json.dumps({**base_report(), **changes}), encoding="utf-8")
                with self.assertRaisesRegex(report.ReportError, f"(^|; ){field}: broken Unicode"):
                    report.render(self.path)
                self.assertEqual(report.main(["render", str(self.path)]), 2)
                self.assertEqual([p.name for p in self.dir.iterdir()], ["report.json"])
        self.assertEqual(self.write({**base_report(), "title": "\U0001f600"})[1]["title"], "\U0001f600")

    def test_the_page_gets_the_data_as_one_escaped_string(self):
        result, data = self.write({**base_report(), "title": "/*REPORT_DATA*/null", "summary": "</script>\u2028\u2029<!--"})
        page = Path(result["html"]).read_text(encoding="utf-8")
        literal = re.search(r'const TEXT = (".*");\n', page).group(1)
        self.assertFalse(set("<\u2028\u2029") & set(literal))
        self.assertEqual(json.loads(json.loads(literal)), data)

    def test_version_files_are_never_written_through_a_link(self):
        with tempfile.TemporaryDirectory() as other:
            victim = Path(other) / "victim"
            for name in ("v1.html", "v1.json"):
                victim.write_text("{}", encoding="utf-8")
                (self.dir / name).symlink_to(victim)
                self.path.write_text(json.dumps(base_report()), encoding="utf-8")
                with self.subTest(name=name), self.assertRaisesRegex(report.ReportError, "symbolic link"):
                    report.render(self.path)
                self.assertEqual(victim.read_text(encoding="utf-8"), "{}")
                (self.dir / name).unlink()
                self.assertEqual([p.name for p in self.dir.iterdir()], ["report.json"])

    def test_a_failed_write_keeps_the_old_file_and_leaves_nothing_behind(self):
        target = self.dir / "v1.html"
        target.write_text("old", encoding="utf-8")
        with self.assertRaises(UnicodeEncodeError):
            report.write_whole(target, "new \ud800")
        self.assertEqual((target.read_text(encoding="utf-8"), len(list(self.dir.iterdir()))), ("old", 1))

    def test_screenshots_with_look_alike_labels_are_told_apart(self):
        def section(*images):
            return {"shots": [{"label": label, "after": image} for label, image in zip(("A", "A", "A (2)"), images)]}
        self.assertEqual(report.previous_values(section("1", "new", "3"), section("1", "2", "3"))["shots"], {"replaced": ["A (2), after"]})

    def test_every_change_version_is_kept_for_the_filter(self):
        self.write(base_report())
        second = base_report()
        second["items"][1]["status"] = "in-review"
        self.write(second)
        third = base_report()
        third["items"][1]["status"] = "done"
        _, data = self.write(third)
        self.assertEqual(next(i for i in data["items"] if i["id"] == "T-002")["changes"], [1, 2, 3])

    def test_cli_returns_2_on_bad_input(self):
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(report.main(["render", str(self.path)]), 2)


if __name__ == "__main__":
    unittest.main()
