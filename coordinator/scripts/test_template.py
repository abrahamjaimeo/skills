"""Tests for assets/report.html: render real reports and drive the page in headless Chrome.

Needs only Python and an installed Chrome or Chromium (set CHROME to choose one); without a browser
every test here is skipped. The test browser has no network. Checks of drawn Mermaid diagrams also need the pinned
Mermaid file: name a local copy in MERMAID_JS or install it in node_modules, or only those checks are skipped.
"""
import base64
import copy
import hashlib
import json
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

import report
from test_report import JPEG, OTHER_PNG, PNG, why_map

os.environ.pop("CLAUDE_CODE_SESSION_ID", None)  # the pages drawn here must not take in the agents of a real session

BROWSERS = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Chromium.app/Contents/MacOS/Chromium")
TIMEOUT = 30
KEYS = {"Tab": 9, "Escape": 27, "ArrowRight": 39, "ArrowDown": 40}
SHIFT = 8
ATTACK = "<img src=x onerror='window.PWNED=1'><script>window.PWNED=1</script>"
SEQUENCE = ("sequenceDiagram\n  participant U as User\n  participant A as Share API\n  U->>A: share note\n"
            "  Note over A: checks the owner\n  A->>A: sign link\n  A-->>U: link")
SAKURA = {
    "light": "bg #F7F5EE surface #FFFDF7 surface-alt #ECE8DA ink #1F1F28 muted #555466 line #DBD6C7 line-strong #C0B9A6 accent #5E4685 accent-soft #EFEBF6 "
             "accent-text #4E3970 accent-ink #FFFFFF series-1 #5E4685 series-2 #AA3E5D series-3 #2E695E series-4 #A3511E ok-bg #E6F1EE ok-ink #225249 "
             "warn-bg #F9ECE2 warn-ink #854015 danger-bg #F8E6EC danger-ink #8C304B code-bg #ECE8DA code-ink #1F1F28",
    "dark": "bg #1F1F28 surface #262632 surface-alt #2E2E3E ink #DCD7BA muted #A9A48C line #3B3B4D line-strong #52526B accent #B59EDB accent-soft #342C47 "
            "accent-text #CBB8EA accent-ink #1F1F28 series-1 #B59EDB series-2 #E489A6 series-3 #98BB6C series-4 #FFA066 ok-bg #273624 ok-ink #B5D28E "
            "warn-bg #3D291C warn-ink #FFB282 danger-bg #402230 danger-ink #F0A8BF code-bg #2E2E3E code-ink #DCD7BA"}
CDN = ("https://cdnjs.cloudflare.com/", "https://fonts.googleapis.com/", "https://fonts.gstatic.com/")
MERMAID_URL = CDN[0] + "ajax/libs/mermaid/10.9.1/mermaid.min.js"
MERMAID_SHA512 = "6a80OTZVmEJhqYJUmYd5z8yHUCDlYnj6q9XwB/gKOEyNQV/Q8u+XeSG59a2ZKFEHGTYzgfOQKYEBtrZV7vBr+Q=="
LOOP = "sequenceDiagram\n  loop every day\n    A->>B: ping\n  end"


def find_browser():
    """Path of an installed browser, or None."""
    return next(filter(None, map(shutil.which, filter(None, (os.environ.get("CHROME"), *BROWSERS)))), None)


def find_mermaid():
    """The pinned Mermaid file from this machine, or None. Another version would be refused by the page's integrity hash."""
    places = (os.environ.get("MERMAID_JS"), report.TEMPLATE.parent.parent / "node_modules/mermaid/dist/mermaid.min.js")
    for path in map(Path, filter(None, places)):
        if path.is_file():
            content = path.read_bytes()
            if base64.b64encode(hashlib.sha512(content).digest()).decode() == MERMAID_SHA512:
                return content
    return None


class Browser:
    """Headless Chrome over its debugging pipe: no driver, no port and no extra package."""

    def __init__(self, path, profile):
        read_in, self.out = os.pipe()
        self.inp, write_out = os.pipe()
        flags = ["--headless=new", "--remote-debugging-pipe", "--no-first-run", "--disable-gpu", "--disable-background-networking",
                 "--host-resolver-rules=MAP * ~NOTFOUND", f"--user-data-dir={profile}"]
        if os.geteuid() == 0:
            flags.append("--no-sandbox")  # Chrome refuses to start as root without it, as in CI containers
        # Chrome reads commands on descriptor 3 and answers on 4; high numbers first, so the two moves cannot collide
        move = f'exec 8<&{read_in} 9>&{write_out}; exec 3<&8 4>&9 8<&- 9>&-; exec "$0" "$@"'
        self.process = subprocess.Popen(["/bin/bash", "-c", move, path, *flags], pass_fds=(read_in, write_out), start_new_session=True,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(read_in)
        os.close(write_out)
        self.buffer, self.count, self.session, self.errors, self.requests, self.mermaid = b"", 0, None, [], [], find_mermaid()
        try:
            target = self.call("Target.createTarget", url="about:blank")["targetId"]
            self.session = self.call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
            for domain in ("Page", "Runtime", "Log"):
                self.call(domain + ".enable")
            self.call("Fetch.enable", patterns=[{"urlPattern": "http*"}])
        except BaseException:
            self.close()
            raise

    def send(self, method, **params):
        self.count += 1
        message = {"id": self.count, "method": method, "params": params}
        if self.session:
            message["sessionId"] = self.session
        rest = json.dumps(message).encode() + b"\0"
        while rest:
            rest = rest[os.write(self.out, rest):]
        return self.count

    def call(self, method, **params):
        number = self.send(method, **params)
        deadline = time.monotonic() + TIMEOUT
        while True:
            while b"\0" not in self.buffer:
                if not select.select([self.inp], [], [], max(0, deadline - time.monotonic()))[0]:
                    raise TimeoutError(method)
                chunk = os.read(self.inp, 1 << 20)
                if not chunk:
                    raise ConnectionError("the browser closed")
                self.buffer += chunk
            raw, _, self.buffer = self.buffer.partition(b"\0")
            answer = json.loads(raw)
            if answer.get("id") == number:
                if "error" in answer:
                    raise RuntimeError(f"{method}: {answer['error']}")
                return answer["result"]
            self.note(answer.get("method"), answer.get("params", {}))

    def note(self, event, params):
        """Answer the page's web requests, and keep what a person would see in red in the console except the blocked CDN files."""
        if event == "Fetch.requestPaused":
            self.requests.append(params["request"]["url"])
            self.answer(params["requestId"], params["request"]["url"])
        if event == "Runtime.exceptionThrown" or (event == "Runtime.consoleAPICalled" and params["type"] in ("error", "assert")):
            self.errors.append(params)
        elif event == "Log.entryAdded" and params["entry"]["level"] == "error" and not (
                params["entry"]["source"] == "network" and params["entry"].get("url", "").startswith(CDN)):
            self.errors.append(params["entry"])

    def answer(self, request, url):
        """Nothing leaves this machine: Mermaid comes from the local copy, everything else is refused at once."""
        if url == MERMAID_URL and self.mermaid:
            self.send("Fetch.fulfillRequest", requestId=request, responseCode=200, body=base64.b64encode(self.mermaid).decode(),
                      responseHeaders=[{"name": "Access-Control-Allow-Origin", "value": "*"}, {"name": "Content-Type", "value": "text/javascript"}])
        else:
            self.send("Fetch.failRequest", requestId=request, errorReason="BlockedByClient")

    def js(self, code):
        """Run an async function body in the page and return its value."""
        answer = self.call("Runtime.evaluate", expression="(async () => {" + code + "})()", awaitPromise=True, returnByValue=True, userGesture=True)
        if "exceptionDetails" in answer:
            raise AssertionError(answer["exceptionDetails"]["exception"].get("description"))
        return answer["result"].get("value")

    def key(self, name, modifiers=0):
        for kind in ("rawKeyDown", "keyUp"):
            self.call("Input.dispatchKeyEvent", type=kind, key=name, code=name, windowsVirtualKeyCode=KEYS[name], modifiers=modifiers)

    def open(self, path, width=1440, height=900):
        self.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
        self.system_theme("light")
        self.call("Page.navigate", url="about:blank")
        self.errors.clear()
        self.requests.clear()
        self.call("Page.navigate", url=Path(path).as_uri())
        deadline = time.monotonic() + TIMEOUT
        while self.js("return document.readyState + location.protocol") != "completefile:":
            if time.monotonic() > deadline:
                raise TimeoutError("page load")
            time.sleep(.05)
        self.js("document.documentElement.style.scrollBehavior = 'auto'; await drawing")

    def system_theme(self, name):
        self.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": name}, {"name": "prefers-reduced-motion", "value": "reduce"}])

    def close(self):
        """Stop Chrome and its helper processes, also when it hangs."""
        os.close(self.out)
        try:
            os.killpg(self.process.pid, signal.SIGKILL)  # the profile is temporary, so nothing needs a clean exit
        except (ProcessLookupError, PermissionError):
            pass  # already gone; macOS answers with a permission error while the dead process waits to be collected
        self.process.wait(TIMEOUT)
        os.close(self.inp)


def first_report():
    """Every item kind and every section type, in the wrong order on purpose."""
    return {
        "id": "R-001", "kind": "delivery", "title": "Sharing " + ATTACK, "summary": "Done with `code` and **bold**. " + ATTACK,
        "asks": ["Approve the **rollout**"], "stats": [{"label": "Coverage", "value": "86%"}, {"label": "Same", "value": "1"}],
        "items": [
            {"id": "D-1", "kind": "decision", "title": "Storage", "priority": 3, "status": "decided"},
            {"id": "T-2", "title": "Low impact", "priority": 1, "impact": "low", "status": "doing", "owner": "codex"},
            {"id": "T-1", "title": ATTACK, "priority": 1, "impact": "high", "status": "todo", "owner": "codex", "reviewer": "opus",
             "rounds": 2, "size": 62, "tier": "top", "detail": ATTACK, "note": ATTACK, "flag": "needs you"},
            {"id": "G-1", "kind": "gap", "title": "Rate limit", "priority": 2, "status": "open"},
            {"id": "X-1", "title": "No status", "priority": 5, "owner": "codex"},
            {"id": "X-2", "title": "Goes away", "priority": 9, "status": "parked"},
            {"id": "R-1", "kind": "ruling", "title": "Kept the helper", "priority": 4}],
        "sections": [
            {"id": "s-text", "title": "Text only", "text": "First **words**. " + ATTACK},
            {"id": "s-seq", "title": "Sequence", "mermaid": SEQUENCE},
            {"id": "s-flow", "title": "Flow", "mermaid": "flowchart LR\n  A[Start] --> B{Choice}\n  B --> C[End]"},
            {"id": "s-loop", "title": "Loop", "mermaid": LOOP},
            {"id": "s-line", "title": "Line", "chart": {"type": "line", "unit": "%", "labels": ["r1", "r2", "r3"], "series": [{"name": "notes", "values": [78, 86, 93]}]}},
            {"id": "s-bar", "title": "Bar", "chart": {"type": "bar", "unit": "ms", "labels": ["p50", "p95"], "series": [{"name": "before", "values": [420, 760]}, {"name": "after", "values": [-20, 340]}]}},
            {"id": "s-shots", "title": "Shots", "shots": [{"label": "Settings", "before": "a.png", "after": "a.png"}]}]}


def second_report():
    """The same report one version later: one entry of each kind of change."""
    data = copy.deepcopy(first_report())
    data["summary"] += " More."
    data["stats"][0]["value"] = "93%"
    items = {item["id"]: item for item in data["items"]}
    items["T-1"]["status"] = "done"
    data["items"] = [item for item in data["items"] if item["id"] != "X-2"] + [{"id": "T-9", "title": "Added later", "priority": 6, "status": "todo"}]
    data["sections"][0].update(title="Text renamed", text="Second words.")
    return data


@unittest.skipUnless(os.name == "posix" and find_browser(), "no Chrome or Chromium installed")
class TemplateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.tmp, ignore_errors=True)
        folder = cls.tmp / "report"
        folder.mkdir()
        (folder / "a.png").write_bytes(PNG)
        for data in (first_report(), second_report()):
            (folder / "report.json").write_text(json.dumps(data), encoding="utf-8")
            result = report.render(folder / "report.json")
        cls.first, cls.second = folder / "v1.html", Path(result["html"])
        cls.browser = Browser(find_browser(), cls.tmp / "profile")
        cls.addClassCleanup(cls.browser.close)

    def open(self, path=None, **size):
        self.browser.open(path or self.second, **size)
        return self.browser.js

    def report(self, *versions):
        """Render one or more versions of a report, given as changes to a small valid one, and open the last."""
        folder = Path(tempfile.mkdtemp(dir=self.tmp))
        for name, image in {"a.png": PNG, "b.png": OTHER_PNG, "c.jpg": JPEG}.items():
            (folder / name).write_bytes(image)
        for changes in versions:
            (folder / "report.json").write_text(json.dumps({"id": "R-9", "kind": "delivery", "title": "Small", "summary": "Words.", **changes}), encoding="utf-8")
            path = report.render(folder / "report.json")["html"]
        return path

    def need_mermaid(self):
        if not self.browser.mermaid:
            self.skipTest("no local copy of the pinned Mermaid file")
        self.assertTrue(self.browser.js("return Boolean(window.mermaid)"), "the pinned Mermaid file must load")

    def becomes(self, code, expected, message=None):
        """Read the page until it shows what is expected, for at most five seconds."""
        deadline = time.monotonic() + 5
        while (seen := self.browser.js(code)) != expected and time.monotonic() < deadline:
            time.sleep(.02)
        self.assertEqual(seen, expected, message)

    def test_items_of_all_kinds_show_in_the_generator_order_with_glyph_and_text(self):
        js = self.open()
        rows = js("return $$('.matrix tbody tr').map(r => [r.querySelector('.id').innerText, r.cells[3].innerText])")
        self.assertEqual(rows, [["T-1\ntask", "● done"], ["T-2\ntask", "◐ doing"], ["G-1\ngap", "○ open"], ["D-1\ndecision", "● decided"],
                                ["R-1\nruling", ""], ["X-1\ntask", ""], ["T-9\ntask", "○ todo"]])
        cells = js("return $$('.matrix tbody tr')[0].innerText")
        for text in ("P1 · high", "codex · opus", "2 rounds · 62 · top", "⚑ needs you"):
            self.assertIn(text, cells)

    def test_every_section_type_renders(self):
        js = self.open()
        seen = js("""return $$('[id^=section-]').map(s => [s.querySelector('h2').innerText, s.querySelectorAll('.seq-row').length,
            s.querySelectorAll('pre.mermaid').length, s.querySelectorAll('.plot svg').length, s.querySelectorAll('.shots img').length, s.querySelectorAll('.expand').length])""")
        self.assertEqual(seen, [["Text renamed", 0, 0, 0, 0, 0], ["Sequence", 3, 0, 0, 0, 1], ["Flow", 0, 1, 0, 0, 1], ["Loop", 0, 1, 0, 0, 1],
                                ["Line", 0, 0, 1, 0, 1], ["Bar", 0, 0, 1, 0, 1], ["Shots", 0, 0, 0, 2, 1]])
        self.assertEqual(js("return $$('.shots img').map(i => i.naturalWidth)"), [1, 1])
        self.assertEqual(js("return $$('.plot rect.mark').map(r => +r.getAttribute('height') > 0)"), [True] * 4, "negative bars must be drawn too")

    def test_order_is_outcome_figures_evidence_matrix_and_absent_parts_leave_no_band(self):
        js = self.open()
        self.assertEqual(js("return $$('.band').map(b => b.id.replace(/-\\d+/, ''))"), ["outcome", "figures"] + ["section"] * 7 + ["matrix", "removed"])
        self.assertEqual(js("return $$('.rail-num').map(n => +n.innerText)"), list(range(1, 12)))
        folder = self.tmp / "bare"
        folder.mkdir()
        (folder / "report.json").write_text(json.dumps({"id": "R-2", "kind": "proposal", "title": "Bare", "summary": "Only this."}), encoding="utf-8")
        js = self.open(report.render(folder / "report.json")["html"])
        self.assertEqual(js("return $$('.band h2').map(h => h.innerText)"), ["Outcome"])
        self.assertEqual(self.browser.errors, [])

    def test_sequence_steps_drive_the_inspector_from_the_diagram_data(self):
        js = self.open()
        self.assertEqual(js("return $$('.actor .name').map(t => t.textContent)"), ["User", "Share API"])
        inspect = "return document.querySelector('.seq-inspector').innerText"
        self.assertIn("share note", js(inspect))
        self.assertIn("Note over Share API\nchecks the owner", js(inspect))
        self.assertIn("Step 03 of 3", js("$$('.seq-row')[2].dispatchEvent(new MouseEvent('click', {bubbles: true}));" + inspect))
        self.assertIn("Share API → User · dashed arrow", js(inspect))
        js("$$('.seq-row')[0].focus()")
        self.browser.key("ArrowDown")
        self.assertIn("sign link", js(inspect))

    def test_sequence_parser_reads_plain_diagrams_and_leaves_the_rest_to_mermaid(self):
        js = self.open()
        parse = "const m = parseSequence(%s); return m && m.steps.map(s => [m.actors[s.from].id, m.actors[s.to].id, s.dashed, s.label])"
        head = "sequenceDiagram\n"
        for source, expected in {
            head + "participant DB as Notes store\napi-gw->>DB: read: all\nDB-->>api-gw: rows": [["api-gw", "DB", False, "read: all"], ["DB", "api-gw", True, "rows"]],
            head + "A-xB: lost\n\nA-)B: async\nNote over A,B: both": [["A", "B", False, "lost"], ["A", "B", False, "async"]],
            **dict.fromkeys([
                head + "A->>B: one; B->>A: two", head + "A->>B: x\nNote over A: n; A->>B: hidden", head + "A->>B: x\nNote over Z: z", head + "A->>B: x\nNote over A,Z: z",
                head + "A->>B: x # trailing", head + "A->>B: x %% trailing", head + "%% comment\nA->>B: x", head + "autonumber\nA->>B: x", head + "A->>+B: x\nB-->>-A: y",
                head + "A->>B: x\nactivate B", head + "A->>B: x\nsomething else", head + "A->>B:", head + "participant A as wrap:Al\nA->>B: x", head + "participant A as Al: x\nA->>B: x", head + "A->>B: x\nNote over A: wrap: n", head + "A<<->>B: both", head + "box Team\nA->>B: x\nend",
                head + "svc-xray->>B: x", LOOP, "sequenceDiagram", "graph LR; A-->B"]),
        }.items():
            with self.subTest(source=source):
                self.assertEqual(js(parse % json.dumps(source)), expected)

    def test_sequence_with_a_line_the_component_cannot_show_is_left_to_mermaid(self):
        js = self.open(self.report({"sections": [{"id": "s", "title": "S", "mermaid": "sequenceDiagram\nA->>B: one; B->>A: two"}]}))
        self.assertEqual(js("return [$$('.sequence').length, $$('pre.mermaid').length]"), [0, 1])
        self.need_mermaid()
        self.assertEqual(js("await drawing; return $$('pre.mermaid .messageText').map(t => t.textContent)"), ["one", "two"])

    def test_play_walks_the_steps_and_only_a_choice_is_announced(self):
        js = self.open()
        state = "return [document.querySelector('.seq-inspector .step').innerText, $$('.seq-row').findIndex(r => r.classList.contains('on')), document.querySelector('.seq-inspector').getAttribute('aria-live'), act('play').getAttribute('aria-pressed')]"
        js("window.act = name => document.querySelector(`[data-act=${name}]`); window.setInterval = tick => { window.tick = tick; return 1; }; act('play').click()")
        self.assertEqual(js("tick();" + state), ["Step 02 of 3", 1, "off", "true"])
        self.assertEqual(js("tick(); tick();" + state), ["Step 01 of 3", 0, "off", "true"])
        self.assertEqual(js("act('next').click();" + state), ["Step 02 of 3", 1, "polite", "false"])
        self.assertEqual(js("$$('.seq-row')[2].dispatchEvent(new MouseEvent('mouseenter'));" + state), ["Step 03 of 3", 2, "off", "false"])
        self.assertEqual(js("const box = document.querySelector('.asks'); return [box.getAttribute('role'), box.getAttribute('aria-labelledby').split(' ').map(i => document.getElementById(i).innerText.trim()).join(', '), $$('.asks [aria-live], .asks[aria-live]').map(e => e.id + ' ' + e.getAttribute('aria-live')).join()]"),
                         ["region", "Decisions still needed from you, 1 open", "open-asks polite"])

    def test_copy_confirms_and_a_refused_clipboard_is_shown(self):
        copy_with = ("Object.defineProperty(navigator, 'clipboard', {configurable: true, value: %s}); const b = document.querySelector('[data-act=copy]');"
                     "document.querySelector('[data-act=source]').click(); b.click()")
        shown = "const b = document.querySelector('[data-act=copy]'); return [isShown(b), b.innerText, window.copied ?? null]"
        for clipboard, expected in {"{writeText: async text => { window.copied = text; }}": [True, "Copied", SEQUENCE],
                                    "{writeText: async () => { throw new DOMException('blocked', 'NotAllowedError'); }}": [True, "Copy failed", None],
                                    "undefined": [True, "Copy failed", None]}.items():
            with self.subTest(clipboard=clipboard):
                self.open()(copy_with % clipboard)
                self.becomes(shown, expected)
                self.assertEqual(self.browser.errors, [])

    def test_hovering_a_flowchart_node_lights_its_edges(self):
        js = self.open()
        self.need_mermaid()
        hover = "await drawing; const over = s => document.querySelector(s).dispatchEvent(new MouseEvent('mouseover', {bubbles: true})); over('%s'); return $$('.hot').length"
        self.assertEqual(js(hover % "pre.mermaid .node[id*=\"-B-\"]"), 2)
        self.assertEqual(js(hover % "pre.mermaid .node[id*=\"-A-\"]"), 1)
        self.assertEqual(js(hover % "pre.mermaid"), 0)

    def test_previous_text_diagram_chart_and_screenshots(self):
        chart = {"type": "bar", "labels": ["a", "b"], "series": [{"name": "n", "values": [1, 2]}, {"name": "<m>", "values": [3, 4]}]}
        old = "Old **words**. " + ATTACK + " long" * 60
        js = self.open(self.report(
            {"sections": [{"id": "s", "title": "S", "text": old, "mermaid": "graph LR; Old-->B", "chart": chart, "shots": [{"label": "Main", "before": "a.png", "after": "a.png"}]}]},
            {"sections": [{"id": "s", "title": "S", "text": "New.", "mermaid": "graph LR; New-->B", "chart": {**chart, "labels": ["a", "c"]}, "shots": [{"label": "Main", "before": "a.png", "after": "b.png"}]}]}))
        self.assertEqual(js("return $$('details.was').map(d => [d.open, d.innerText.trim()])"), [[False, "previous text"], [False, "previous diagram source"], [False, "previous chart"]])
        js("$$('details.was').forEach(d => { d.open = true; })")
        self.becomes("const s = document.querySelector('.was .plot svg').getBoundingClientRect(); return s.height === 180 && s.width <= 640 && s.width > 100", True)
        previous = js("return $$('details.was').map(d => d.innerText)")
        self.assertIn("Old words. " + ATTACK + " long" * 60, previous[0])
        self.assertIn("graph LR; Old-->B", previous[1])
        self.assertIn("Selected b: n 2 · <m> 4", previous[2])
        self.assertEqual(js("return $$('details.was .legend span').map(s => s.innerText)"), ["n", "<m>"])
        self.assertIn("screenshot replaced in v2: Main, after", js("return document.getElementById('section-0').innerText"))
        self.assertEqual(js("return [$$('.shots img').length, window.PWNED ?? null]"), [2, None])

    def test_previous_summary_and_asks(self):
        show = "$$('details.was').forEach(d => { d.open = true; }); return $$('details.was').map(d => [d.parentElement.className, d.innerText.trim().split(/\\n+/)])"
        first = {"summary": "Old **words**. " + ATTACK, "asks": ["Approve the rollout on Monday", "Drop " + ATTACK]}
        js = self.open(self.report(first, {"summary": "New.", "asks": ["Approve the rollout on Tuesday", "Buy `disk`"]}))
        self.assertEqual(js("return $$('details.was[open]').length"), 0)
        self.assertEqual(js(show), [["outcome", ["previous summary", "Old words. " + ATTACK]],
                                    ["asks", ["previous decisions", "reworded: Approve the rollout on Monday → Approve the rollout on Tuesday", "removed: Drop " + ATTACK, "added: Buy disk"]]])
        self.assertEqual(js("return [window.PWNED ?? null, $$('.band img').length]"), [None, 0])
        js = self.open(self.report({"asks": ["Only one"]}, {"asks": []}))
        self.assertEqual(js(show), [["outcome", ["previous decisions", "removed: Only one"]]])
        js = self.open(self.report({"asks": ["One", "Two"]}, {"asks": ["Two", "One"]}))
        self.assertEqual(js(show), [["asks", ["previous decisions", "Only the order changed."]]])

    def test_a_malformed_old_value_never_breaks_the_page(self):
        chart = {"type": "bar", "labels": ["a", "b"], "series": [{"values": [1, 2]}]}
        base = {"asks": ["A"], "items": [{"id": "T", "title": "Task"}], "stats": [{"label": "L", "value": "1"}],
                "sections": [{"id": "s", "title": "S", "text": "Old.", "chart": chart}]}
        path = Path(self.report(base, {**base, "asks": ["B"], "sections": [{**base["sections"][0], "text": "New."}]}))
        page, data = path.read_text(encoding="utf-8"), json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        payload = re.search(r'const TEXT = (".*");', page).group(1)
        bad_charts = [{}, None, 7, "x", [], {"labels": ["a"]}, {"labels": [], "series": []}, {"labels": ["a"], "series": [None]}, {"labels": ["a"], "series": [{}]},
                      {"labels": ["a"], "series": [{"values": ["x"]}]}, {"labels": [{}], "series": [{"values": [1]}]}, {"labels": ["a", "b"], "series": [{"values": [1]}]},
                      {"labels": ["a"], "unit": {}, "series": [{"values": [1]}]}]
        for was in [{"chart": bad} for bad in bad_charts] + [None, "text", 7, ["x"], {"shots": None}, {"shots": {"removed": 5}}, {"shots": {"removed": [{}]}}, {"text": {}}, {"title": [{}]}]:
            with self.subTest(was=was):
                for entry in (*data["items"], *data["sections"], *data["stats"]):
                    entry.update(added=1, changed=2, changes=[2], was=was if not isinstance(was, dict) else {**was, "note": "KEPT"})
                data["field_was"] = {"summary": was if isinstance(was, dict) else {}, "asks": {"reworded": was, "added": 5}}
                path.write_text(page.replace(payload, json.dumps(json.dumps(data)).replace("<", "\\u003c")), encoding="utf-8")
                js = self.open(path)
                self.assertEqual(js("return [$$('.band').length, $$('.matrix tbody tr').length, $$('.plot svg').length]"), [4, 1, 1])
                self.assertEqual(js("return $$('s').filter(s => s.innerText === 'KEPT').length"), 3 if isinstance(was, dict) else 0)
                self.assertEqual(self.browser.errors, [])

    def test_asks_that_were_too_many_to_compare_say_so(self):
        with unittest.mock.patch.object(report, "ASK_WORK_MAX", 0):
            path = self.report({"asks": ["Approve it"]}, {"asks": ["Approve it now"]})
        js = self.open(path)
        text = js("const d = $$('details.was').find(d => d.innerText.includes('decisions')); d.open = true; return d.innerText")
        for words in ("Too many to compare", "removed: Approve it", "added: Approve it now"):
            self.assertIn(words, text)

    def test_a_chart_with_a_huge_number_of_points_does_not_overflow_the_stack(self):
        js = self.open()
        self.assertEqual(js("""const spec = {type: 'line', labels: Array(200000).fill('a'), series: [{values: Array.from({length: 200000}, (_, i) => i - 5)}]};
            CHARTS.push(spec); const box = document.createElement('div'); box.dataset.chart = CHARTS.length - 1; box.dataset.picked = 0;
            const outer = document.createElement('div'); outer.append(document.createElement('div'), document.createElement('div')); outer.firstChild.append(box);
            drawChart(box); return box.querySelectorAll('circle').length"""), 200000)

    def test_a_jpeg_screenshot_is_shown(self):
        js = self.open(self.report({"sections": [{"id": "s", "title": "S", "shots": [{"label": "Main", "after": "c.jpg"}]}]}))
        self.becomes("return $$('.shots img').map(i => i.naturalWidth)", [1])

    def test_small_chart_values_get_distinct_ticks(self):
        ticks = "return $$('.plot text[text-anchor=end]').map(t => t.textContent)"
        for values, expected in {(0.001, 0.004): ["0", "0.001", "0.002", "0.003", "0.004"], (0.3, 0.7): ["0", "0.175", "0.35", "0.525", "0.7"],
                                 (0, 400): ["0", "100", "200", "300", "400"], (0, 0): ["0", "0.25", "0.5", "0.75", "1"], (-2, 3): ["-2", "-0.75", "0.5", "1.75", "3"]}.items():
            with self.subTest(values=values):
                js = self.open(self.report({"sections": [{"id": "s", "title": "S", "chart": {"type": "bar", "labels": ["a", "b"], "series": [{"values": values}]}}]}))
                self.assertEqual(js(ticks), expected)

    def test_selected_value_is_scrolled_into_view_inside_its_panel_only(self):
        labels = [f"release-{n}" for n in range(12)]
        path = self.report({"sections": [{"id": "s", "title": "S", "chart": {"type": kind, "labels": labels, "series": [{"values": list(range(12))}]}} for kind in ("bar",)]
                            + [{"id": "l", "title": "L", "chart": {"type": "line", "labels": labels, "series": [{"values": list(range(12))}]}}]})
        js = self.open(path, width=390)
        visible = ("return $$('.plot').map(p => { const v = p.parentElement.getBoundingClientRect(), r = p.parentElement.nextElementSibling.getBoundingClientRect(); "
                   "const t = [...p.querySelectorAll('text.val')].find(t => t.textContent.startsWith('release')); const b = t.getBoundingClientRect(); "
                   "return [t.textContent, b.left >= v.left - 1 && b.right <= v.right + 1 && r.left === v.left && r.width <= v.width, scrollX, scrollY]; })")
        self.assertEqual(js("return [$$('.scroll').map(p => p.scrollWidth > p.clientWidth), $$('.pbody').map(p => p.scrollWidth === p.clientWidth)]"), [[True] * 2] * 2)
        self.becomes(visible, [["release-11", True, 0, 0]] * 2)
        press = "$$('.plot').forEach(p => { for (let i = 0; i < %d; i++) p.dispatchEvent(new KeyboardEvent('keydown', {key: '%s'})); });"
        js(press % (11, "ArrowLeft"))
        self.becomes(visible, [["release-0", True, 0, 0]] * 2)
        js(press % (6, "ArrowRight"))
        self.becomes(visible, [["release-6", True, 0, 0]] * 2)

    def test_text_markup_is_bold_code_and_lists_only(self):
        js = self.open()
        for text, expected in {"**run `make`** now": "<strong>run <code>make</code></strong> now", "`a **b** c`": "<code>a **b** c</code>", "**a** `b` **c": "<strong>a</strong> <code>b</code> **c",
                               "**<i>`<b>`**": "<strong>&lt;i&gt;<code>&lt;b&gt;</code></strong>", "**odd ` tick**": "<strong>odd ` tick</strong>"}.items():
            with self.subTest(text=text):
                self.assertEqual(js(f"return fmt({json.dumps(text)})"), expected)
        self.assertEqual(js("return prose('Intro\\n\\n- one `x`\\n- <b>two\\n\\n- a\\nnot a list')"),
                         "<p>Intro</p><ul><li>one <code>x</code></li><li>&lt;b&gt;two</li></ul><p>- a\nnot a list</p>")
        started = time.monotonic()
        js("return fmt('**' + '`x` '.repeat(5000))")
        self.assertLess(time.monotonic() - started, 5)

    def test_data_cannot_reach_the_page_through_a_prototype(self):
        """Python refuses these fields under their own names; under "__proto__" they must be only a name."""
        path = self.report({"sections": [
            {"id": "c", "title": "Chart", "__proto__": {"chart": {"labels": {"length": "x"}, "series": []}, "text": "INHERITED"}},
            {"id": "s", "title": "Shot", "shots": [{"label": "One", "__proto__": {"after": "https://example.invalid/pixel"}}]}]})
        js = self.open(path)
        self.assertEqual(js("return [$$('.band').map(b => b.id), $$('.plot, img').length, document.body.innerText.includes('INHERITED')]"), [["outcome", "section-0", "section-1"], 0, False])
        self.assertIn(MERMAID_URL, self.browser.requests)
        self.assertEqual([url for url in self.browser.requests if not url.startswith(CDN)], [])
        self.assertEqual(self.browser.errors, [])

    def test_only_an_embedded_image_is_ever_shown(self):
        js = self.open()
        self.assertEqual(js("return section({title: 'S', shots: [{after: 'https://example.invalid/pixel', before: 'file:///x.png'}]}, 9).includes('<img')"), False)

    def test_any_text_survives_the_trip_into_the_page(self):
        text = "\u2028\u2029 \\ \" ' `x` </script><!-- /*REPORT_DATA*/null __REPORT_TITLE__ \U0001f600"
        js = self.open(self.report({"title": text, "summary": text}))
        self.assertEqual(js("return [DATA.title, DATA.summary, document.title]"), [text, text, text.replace("\u2028\u2029 ", "\u2028\u2029 ") + " v1"])
        self.assertEqual(self.browser.errors, [])

    def test_the_test_browser_reaches_nothing_outside(self):
        js = self.open()
        self.assertEqual(js("return Promise.all(['https://example.com/', 'http://127.0.0.1:9/'].map(url => fetch(url, {mode: 'no-cors'}).then(() => 'reached', () => 'blocked')))"), ["blocked"] * 2)

    def test_a_sequence_with_many_participants_is_read_without_searching_the_list(self):
        js = self.open()
        source = "sequenceDiagram\n" + "\n".join(f"P{n}->>P{n + 1}: m{n}" for n in range(300))
        searches = js("let calls = 0; for (const name of ['find', 'findIndex', 'indexOf']) { const own = Array.prototype[name]; Array.prototype[name] = function (...a) { calls++; return own.apply(this, a); }; }"
                      f"const m = parseSequence({json.dumps(source)}); return [m.actors.length, m.steps.length, m.steps[299].to, calls]")
        self.assertEqual(searches, [301, 300, 300, 0])

    def test_long_unbroken_words_never_widen_the_page(self):
        word = "W" * 70
        chart = {"type": "bar", "title": word, "labels": [word, "b"], "series": [{"name": word, "values": [1, 2]}]}
        path = self.report(*({"id": word, "title": word, "project": word, "summary": f"`{word}` {word}{extra}", "asks": [f"`{word}`"], "stats": [{"label": word, "value": word + extra, "note": word}],
                              "items": [{"id": word, "title": word, "owner": word, "detail": word}] + [{"id": "gone", "title": word}] * (not extra),
                              "sections": [{"id": "a", "title": f"`{word}`", "text": word + extra, "chart": chart, "shots": [{"label": word, "after": "a.png"}]},
                                           {"id": "b", "title": word, "mermaid": f"sequenceDiagram\n{word}->>B: {word}"}, {"id": "c", "title": word, "mermaid": f"graph LR; {word}-->B"}]} for extra in ("", "x")))
        for width in (390, 1440):
            with self.subTest(width=width):
                js = self.open(path, width=width)
                self.assertLessEqual(js("await drawing; return document.documentElement.scrollWidth - innerWidth"), 0)
                outside = "const all = $$('h1, h2, h3, .sub, .bar > span, .topbar .num'); return [all.length > 0, all.filter(e => e.getBoundingClientRect().right > innerWidth).map(e => e.outerHTML.slice(0, 80))]"
                self.assertEqual(js(outside), [True, []])

    def test_version_marks_previous_values_and_removed_entries(self):
        js = self.open()
        marks = js("return Object.fromEntries($$('.matrix tbody tr').map(r => [r.cells[0].innerText.split('\\n')[0], r.querySelector('.stamp')?.innerText || '']))")
        self.assertEqual({k: v for k, v in marks.items() if v}, {"T-1": "· changed in v2", "T-9": "· added in v2"})
        self.assertEqual(js("return $$('.matrix .was').map(w => w.innerText)"), ["was status: todo"])
        section = js("return document.getElementById('section-0').innerText")
        for text in ("changed in v2", "was title: Text only", "was text: First words."):
            self.assertIn(text, section)
        self.assertIn("was: 86%", js("return document.querySelector('.stat').innerText"))
        self.assertIn("changed in v2", js("return document.querySelector('#outcome .bandhead').innerText"))
        self.assertEqual(js("return document.querySelector('.removed').innerText"), "X-2 Goes away · removed in v2")
        self.assertRegex(js("return document.querySelector('footer').innerText"), r"v1 \d{4}-\d\d-\d\d · v2 \d{4}-\d\d-\d\d")
        js = self.open(self.first)
        self.assertEqual(js("return [$$('.matrix tbody tr').length, $$('.stamp, .was, .removed, [data-v]').length]"), [7, 0])

    def test_version_filter_and_search(self):
        js = self.open()
        shown = "return $$('.matrix tbody tr').filter(isShown).map(r => r.cells[0].innerText.split('\\n')[0]).concat($$('.stat, [id^=section-]').filter(isShown).length)"
        search = "const i = document.querySelector('.search input'); i.value = '%s'; i.dispatchEvent(new Event('input'));"
        everything = js(shown)
        self.assertEqual(js("document.querySelector('[data-v=\"2\"]').click();" + shown), ["T-1", "T-9", 2])
        self.assertEqual(js(search % "later" + shown)[0], "T-9")
        self.assertTrue(js(search % "nothing like it" + "return isShown(document.querySelector('.none'))"))
        self.assertEqual(js(search % "" + "document.querySelector('[data-v=\"0\"]').click();" + shown), everything)

    def test_html_in_data_is_shown_as_text_and_never_runs(self):
        js = self.open()
        self.assertEqual(js("return [$$('.seq-row').length, $$('.theme-btn').length > 0, $$('#app .shots img').length]"), [3, True, 2])
        js("$$('.seq-row, .theme-btn').forEach(e => e.dispatchEvent(new MouseEvent('click', {bubbles: true})));"
           "await new Promise(done => { const last = new Image(); last.onerror = done; last.src = 'y'; })")  # an injected image would have failed before this one
        self.assertIsNone(js("return window.PWNED ?? null"))
        self.assertEqual(js("return $$('#app img:not(.shots img), #app script').length"), 0)
        self.assertIn(ATTACK, js("return document.querySelector('h1').innerText"))
        self.assertEqual(js("return document.querySelector('.outcome > p').innerHTML.match(/<(code|strong)>\\w+/g)"), ["<code>code", "<strong>bold"])

    def test_diagram_survives_a_theme_change_while_the_version_filter_hides_it(self):
        js = self.open()
        self.need_mermaid()
        state = "await drawing; const s = $$('pre.mermaid svg'); return [s.length, s[0].getAttribute('viewBox'), getComputedStyle(s[0].querySelector('.node rect')).fill]"
        light = js(state)
        self.assertGreater(float(light[1].split()[2]), 100)
        dark = [light[0], light[1], "rgb(52, 44, 71)"]
        hide, unhide = "document.querySelector('[data-v=\"2\"]').click();", "document.querySelector('[data-v=\"0\"]').click();"
        change = "document.querySelector('[data-set-theme=%s]').click(); await new Promise(r => setTimeout(r)); await drawing;"
        self.assertEqual(js(hide + change % "dark" + unhide + state), dark)
        self.assertEqual(js(hide + change % "light" + unhide + state), light)
        js("delete document.documentElement.dataset.theme;" + hide)
        self.browser.system_theme("dark")
        self.becomes("return document.querySelector('[data-set-theme=dark]').getAttribute('aria-pressed')", "true")
        self.assertEqual(js(unhide + state), dark)

    def test_expand_opens_closes_and_scrolls_by_keyboard_on_the_same_node(self):
        js = self.open(width=390, height=600)
        full = "return $$('.panel.full').length"
        self.assertEqual(js("return $$('.panel').length"), 6)
        for index in range(6):
            with self.subTest(panel=index):
                click = f"$$('.expand')[{index}].click();"
                # a chart is drawn again at its new size; every other drawing must stay the same node
                opened = js(f"const p = $$('.panel')[{index}], drawing = () => p.querySelector('svg:not(.icon), img'), before = drawing(); {click}"
                            "return [p.classList.contains('full'), p.getAttribute('role'), Boolean(before && drawing()), before === drawing() || Boolean(p.querySelector('.plot')), Boolean(p.querySelector('pre.mermaid'))]")
                self.assertEqual(opened[:2] + opened[3:4], [True, "dialog", True])
                if self.browser.mermaid or not opened[4]:
                    self.assertTrue(opened[2], "the panel shows its drawing")
                self.assertEqual(js(click + full), 0, "Close button")
                js(click)
                self.browser.key("Escape")
                self.assertEqual(js(full), 0, "Esc")
                js(click)
                x, y = 5, 300  # the strip of backdrop beside the panel
                for kind in ("mousePressed", "mouseReleased"):
                    self.browser.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)
                self.assertEqual(js(full), 0, "backdrop")
                self.assertEqual(js("return [document.body.style.overflow, $$('.pbody[tabindex]').length, document.getElementById('scrim').hidden]"), ["", 0, True])
        js("$$('.sequence .expand')[0].click()")
        for _ in range(3):
            self.browser.key("Tab", SHIFT)
            self.assertTrue(js("return document.querySelector('.full').contains(document.activeElement)"), "Tab must stay inside")
        js("document.activeElement.blur(); document.querySelector('.full .expand').focus()")
        self.browser.key("Tab")
        self.assertTrue(js("return document.activeElement.matches('.full .pbody') && getComputedStyle(document.activeElement).outlineStyle === 'solid'"))
        self.browser.key("ArrowDown")
        self.becomes("return document.querySelector('.full .pbody').scrollTop > 0", True)

    def test_chart_values_are_reachable_by_keyboard(self):
        js = self.open()
        read = "return document.querySelector('.readout').innerText"
        self.assertEqual(js(read), "Selected r3: notes 93%")
        js("document.querySelector('.plot').focus(); document.querySelector('.plot').dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowLeft'}))")
        self.assertEqual(js(read), "Selected r2: notes 86%")

    def test_agents_open_over_the_page_and_back_returns_to_it(self):
        agents = [{"id": "m", "name": "coordinator", "kind": "coordinator", "model": "opus", "tokens": 9000}]
        chain = (("b", "build", None), ("r", "review", "changes"), ("f", "fix", None), ("q", "review", "pass"))
        for (ident, kind, verdict), before in zip(chain, "mbrf"):
            agents.append({"id": ident, "name": f"T-1 {kind}", "kind": kind, "parent": "m", "from": [before], "task": "T-1", "vendor": "codex", "did": f"<b>{ident}</b> done",
                           **({"verdict": verdict} if verdict else {})})
        for width in (390, 1440):
            js = self.open(self.report({"agents": {"agents": agents, "tasks": [{"id": "T-1", "title": "Export"}]}}), width=width)
            self.assertEqual(js("return [document.querySelector('.agents-view').open, document.querySelector('main').innerText.includes('codex')]"), [False, False])
            seen = js("document.getElementById('open-agents').click(); const d = document.querySelector('.agents-view'); return [d.open, $$('.ag-node', d).length, "
                      "$$('.edge.loop', d).length, d.innerText.includes('<b>r</b> done'), d.scrollWidth - d.clientWidth]")
            self.assertEqual(seen, [True, 5, 1, True, 0])
            seen = js("const d = document.querySelector('.agents-view'); d.querySelector('[data-view=stars]').click(); d.querySelector('[data-id=r]').click(); "
                      "return [$$('.ag-node', d).length, $$('.edge.on.loop', d).length, d.querySelector('.ag-info').innerText.includes('Asked for changes')]")
            self.assertEqual(seen, [5, 1, True])
            self.assertFalse(js("document.querySelector('[data-ag=back]').click(); return document.querySelector('.agents-view').open"))

    def test_a_report_without_agents_says_so(self):
        js = self.open(self.report({"items": [{"id": "T-1", "title": "A", "owner": "codex"}]}))
        text = js("document.getElementById('open-agents').click(); return document.querySelector('.agents-view').innerText")
        self.assertIn("Nobody recorded which agents", text)
        self.assertIn("codex", text)

    def test_ticking_a_decision_updates_the_open_count(self):
        js = self.open()
        self.assertEqual(js("document.querySelector('.asks li button').click(); return document.getElementById('open-asks').innerText"), "0 open")

    def test_page_never_scrolls_sideways_and_stops_at_1920(self):
        for width in (390, 768, 1440, 1920, 2560):
            with self.subTest(width=width):
                js = self.open(width=width)
                self.assertLessEqual(js("return document.documentElement.scrollWidth - innerWidth"), 0)
                self.assertLessEqual(js("return document.querySelector('main').getBoundingClientRect().width"), 1920)

    def test_changing_the_width_raises_no_script_error(self):
        words = {"did": "Wrote this roadmap: 12 items, 4 milestones and 3 left for later.", "model": "claude-opus", "tokens": 120000, "minutes": 8}
        agents = {"agents": [{"id": "m", "name": "coordinator", "kind": "coordinator", **words}, {"id": "b", "name": "T-1 build", "kind": "build", "parent": "m", "from": ["m"], "task": "T-1", **words},
                             {"id": "c", "name": "Earlier planner", "kind": "coordinator", **words}],
                  "tasks": [{"id": "T-1", "title": "Export"}]}
        chart = {"type": "line", "labels": ["a", "b"], "series": [{"values": [1, 2]}]}
        pages = [Path(self.report({"agents": agents, "sections": [{"id": "s-why", "title": "Why", "why_map": why_map(), "chart": chart}]}))]
        other = report.TEMPLATE.parents[2] / "roadmap-planner"
        if other.is_dir():  # it has no browser tests of its own
            data = json.loads((other / "examples" / "roadmap.json").read_text(encoding="utf-8"))
            folder = Path(tempfile.mkdtemp(dir=self.tmp))
            (folder / "roadmap.json").write_text(json.dumps({**data, "agents": agents}), encoding="utf-8")
            subprocess.run([sys.executable, str(other / "scripts" / "roadmap.py"), "render", str(folder / "roadmap.json")], check=True, capture_output=True)
            pages.append(folder / "v1.html")
        for page in pages:
            for dialog in (False, True):
                with self.subTest(page=str(page), dialog=dialog):
                    self.browser.call("Page.navigate", url="about:blank")
                    self.browser.call("Page.navigate", url=page.as_uri())
                    deadline = time.monotonic() + TIMEOUT
                    while not self.browser.js("return document.readyState === 'complete' && !!document.getElementById('open-agents')"):
                        self.assertLess(time.monotonic(), deadline, "page load")
                        time.sleep(.05)
                    self.browser.js("window.seen = []; addEventListener('error', e => seen.push(e.message))" + ("; document.getElementById('open-agents').click()" if dialog else ""))
                    for width in (1400, 1000, 700, 390, 820, 1280):
                        self.browser.call("Emulation.setDeviceMetricsOverride", width=width, height=900, deviceScaleFactor=1, mobile=False)
                        self.browser.js("await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
                    self.assertEqual(self.browser.js("return [document.querySelector('.agents-view').open, seen]"), [dialog, []])

    def test_why_map_lines_reach_their_boxes_and_never_cross_another(self):
        ring = {"why": "x", "lanes": ["A", "B", "C"], "nodes": [{"id": str(i), "title": f"Step {i}", "lane": "ABC"[i * i % 3 if i % 4 else 2], "state": "changed", "why": "x"} for i in range(12)],
                "edges": [{"from": str(i), "to": str((i + jump) % 12), "label": "on failure, retry" if i % 2 else ""} for i in range(12) for jump in (1, 5)]}
        for data in (why_map(), ring):
            js = self.open(self.report({"sections": [{"id": "s-why", "title": "Why", "why_map": data}]}))
            found = js("""const boxes = $$('.map .node').map(n => n.getBoundingClientRect()), base = document.querySelector('.map-stage svg').getBoundingClientRect();
                return $$('.map .link').map(g => { const line = g.querySelector('path'), all = line.getTotalLength(), hits = [], at = d => { const p = line.getPointAtLength(d); return [p.x + base.x, p.y + base.y]; };
                  for (let d = 0; d <= all; d += 3) { const [x, y] = at(d); boxes.forEach((b, i) => { if (x > b.left + 2 && x < b.right - 2 && y > b.top + 2 && y < b.bottom - 2) hits.push(i); }); }
                  const near = ([x, y]) => boxes.findIndex(b => x > b.left - 5 && x < b.right + 5 && y > b.top - 5 && y < b.bottom + 5);
                  return {hits, from: near(at(0)), to: near(at(all))}; })""")
            ids = [node["id"] for node in data["nodes"]]
            self.assertEqual(found, [{"hits": [], "from": ids.index(edge["from"]), "to": ids.index(edge["to"])} for edge in data["edges"]])
            self.assertEqual(self.browser.errors, [])

    def test_why_map_is_no_wider_than_its_busiest_lane_needs(self):
        lanes = {"API": ["server", "access"], "Notes": ["list", "delete", "search"], "Data": ["store", "backup"]}
        links = "server-access access-list access-delete access-search list-store delete-store search-store store-backup"
        data = {"why": "w", "lanes": list(lanes), "nodes": [{"id": i, "title": i, "lane": lane, "state": "added", "why": "w"} for lane, ids in lanes.items() for i in ids],
                "edges": [dict(zip(("from", "to"), link.split("-"))) for link in links.split()]}
        js = self.open(self.report({"sections": [{"id": "s-why", "title": "Why", "why_map": data}]}))
        self.assertEqual(js("return new Set([...document.querySelectorAll('.map .cell')].map(c => c.style.left)).size"), 3)

    def test_why_map_gives_every_change_its_reason_and_becomes_a_list_on_a_phone(self):
        js = self.open(self.report({"sections": [{"id": "s-why", "title": "Why", "why_map": why_map()}]}))
        self.assertEqual(js("return $$('.reasons .badge').map(b => b.innerText)"), ["+ 1", "~ 2", "− 3"])
        self.assertEqual(js("return $$('.reasons p').map(p => p.innerText)"), ["Nothing checked it.", "It now needs the owner.", "It kept private notes."])
        self.assertIn("Anyone with the link", js("return document.querySelector('.map-why').innerText"))
        self.browser.call("Emulation.setDeviceMetricsOverride", width=390, height=800, deviceScaleFactor=1, mobile=False)
        js("await new Promise(done => setTimeout(done, 200))")
        self.assertEqual(js("return [isShown(document.querySelector('.map-stage svg')), isShown(document.querySelector('.reasons')), $$('.node-why').every(isShown), document.documentElement.scrollWidth <= innerWidth]"),
                         [False, False, True, True])
        js("document.querySelector('.map').closest('.panel').querySelector('.expand').click(); await new Promise(done => setTimeout(done, 200))")
        self.assertTrue(js("return isShown(document.querySelector('.map-stage svg'))"), "expanded, the phone shows the whole map")

    def test_why_map_text_never_runs_as_markup(self):
        data = why_map()
        data.update(why=ATTACK, lanes=["API", ATTACK])
        data["nodes"] = [{**node, "title": ATTACK, "note": ATTACK, "why": ATTACK, "lane": ATTACK if node["lane"] == "Store" else "API"} for node in data["nodes"]]
        data["edges"] = [{**edge, "label": ATTACK} for edge in data["edges"]]
        js = self.open(self.report({"sections": [{"id": "s-why", "title": "Why", "why_map": data}]}))
        self.assertEqual(js("return [window.PWNED ?? null, $$('.map img, .map script, .reasons img').length, $$('.map .node').length]"), [None, 0, 4])

    def test_colours_are_the_sakura_tokens_and_pass_contrast_in_both_themes(self):
        js = self.open()
        text = [("ink", "bg", 7), ("ink", "surface", 7), ("ink", "surface-alt", 4.5), ("ink", "accent-soft", 4.5), ("muted", "bg", 4.5), ("muted", "surface", 4.5),
                ("muted", "surface-alt", 4.5), ("muted", "accent-soft", 4.5), ("accent-text", "bg", 4.5), ("accent-text", "surface", 4.5), ("accent-text", "surface-alt", 4.5),
                ("accent-text", "accent-soft", 4.5), ("accent-ink", "accent", 4.5), ("ok-ink", "surface", 4.5), ("ok-ink", "bg", 4.5), ("warn-ink", "surface", 4.5),
                ("warn-ink", "bg", 4.5), ("warn-ink", "warn-bg", 4.5), ("warn-ink", "accent-soft", 4.5), ("danger-ink", "danger-bg", 4.5), ("ok-ink", "ok-bg", 4.5), ("muted", "ok-bg", 4.5), ("muted", "warn-bg", 4.5), ("muted", "danger-bg", 4.5), ("code-ink", "code-bg", 4.5), ("accent", "bg", 3)]
        pairs = text + [(f"series-{n}", "surface", 3) for n in (1, 2, 3, 4)]
        for theme, spec in SAKURA.items():
            tokens = dict(zip(spec.split()[::2], spec.split()[1::2]))
            read = f"const s = getComputedStyle(document.documentElement); return Object.fromEntries({json.dumps(list(tokens))}.map(n => [n, s.getPropertyValue('--' + n).trim()]))"
            self.assertEqual(js(f"document.documentElement.dataset.theme = '{theme}';" + read), tokens)
            js("delete document.documentElement.dataset.theme")
            self.browser.system_theme(theme)
            self.assertEqual(js(read), tokens, "following the system theme")
            for front, back, least in pairs:
                with self.subTest(theme=theme, pair=f"{front} on {back}"):
                    self.assertGreaterEqual(contrast(tokens[front], tokens[back]), least)

    def test_console_stays_clean(self):
        for path in (self.first, self.second):
            self.open(path)
            self.assertEqual(self.browser.errors, [])


def contrast(one, other):
    """WCAG contrast ratio of two #rrggbb colours."""
    def luminance(colour):
        parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        red, green, blue = [p / 12.92 if p <= .03928 else ((p + .055) / 1.055) ** 2.4 for p in parts]
        return .2126 * red + .7152 * green + .0722 * blue
    low, high = sorted((luminance(one), luminance(other)))
    return (high + .05) / (low + .05)


@unittest.skipUnless(os.name == "posix", "needs a POSIX shell")
class BrowserStartTest(unittest.TestCase):
    def test_a_browser_that_exits_at_once_is_reported_as_such(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "chrome"
            fake.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
            fake.chmod(0o755)
            for refusal in (None, PermissionError, ProcessLookupError):  # what the system answers depends on timing
                started, popen = [], subprocess.Popen
                with self.subTest(refusal=refusal), unittest.mock.patch("os.killpg", side_effect=refusal), \
                        unittest.mock.patch("subprocess.Popen", side_effect=lambda *a, **k: started.append(popen(*a, **k)) or started[0]):
                    with self.assertRaises(ConnectionError):
                        Browser(str(fake), tmp)
                    self.assertEqual(started[0].returncode, 1, "the dead process must be collected")

    def test_a_browser_that_hangs_is_an_error_and_is_killed(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake, pid = Path(tmp) / "chrome", Path(tmp) / "pid"
            fake.write_text(f"#!/bin/sh\necho $$ > '{pid}'\nsleep 60\n", encoding="utf-8")
            fake.chmod(0o755)
            with unittest.mock.patch(f"{__name__}.TIMEOUT", 2), self.assertRaises(TimeoutError):
                Browser(str(fake), tmp)
            with self.assertRaises(ProcessLookupError):
                os.killpg(int(pid.read_text()), 0)


class ContractTest(unittest.TestCase):
    """What the generator and the kit require of the file itself; needs no browser."""

    def test_the_agents_view_is_the_same_in_roadmap_planner(self):
        other = report.TEMPLATE.parents[2] / "roadmap-planner"
        if not other.is_dir():
            self.skipTest("roadmap-planner is not installed beside this skill")
        for mine, theirs, pattern in ((report.TEMPLATE, other / "assets" / "roadmap.html", r"/\* Agents view, start.*?/\* Agents view, end \*/"),
                                      (Path(report.__file__), other / "scripts" / "roadmap.py", r"\ndef agents_errors.*?\n\n\n")):
            found = [re.findall(pattern, path.read_text(encoding="utf-8"), re.S) for path in (mine, theirs)]
            self.assertTrue(found[0])
            self.assertEqual(*found)

    def test_markers_pins_and_no_demo_content(self):
        text = report.TEMPLATE.read_text(encoding="utf-8")
        self.assertEqual(text.count(report.DATA_MARK), 1)
        self.assertEqual(text.count(report.TITLE_MARK), 1)
        self.assertIn("<title>" + report.TITLE_MARK + "</title>", text)
        self.assertEqual(re.findall(r'<script[^>]+src="([^"]+)"', text), [MERMAID_URL])
        self.assertEqual(re.findall(r'<link[^>]+href="(https://[^/"]+)', text), ["https://fonts.googleapis.com", "https://fonts.gstatic.com", "https://fonts.googleapis.com"])
        self.assertIn('integrity="sha512-' + MERMAID_SHA512 + '"', text)
        self.assertNotIn("Iris &amp; Sakura", text)
        for needed in ("prefers-color-scheme", "prefers-reduced-motion", "max-width: 1920px"):
            self.assertIn(needed, text)
        for demo in ("STEPS", "RPT-204", "Meridian", "Submit redesign brief"):
            self.assertNotIn(demo, text)

    def test_ci_fetches_a_fixed_https_address_that_the_template_uses(self):
        workflow = report.TEMPLATE.parents[2] / ".github" / "workflows" / "coordinator.yml"
        if not workflow.exists():
            self.skipTest("the installed skill has no workflow")
        text = workflow.read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^ *url=(.*)$", text, re.M), [MERMAID_URL])
        self.assertIn('<script src="' + MERMAID_URL + '" integrity=', report.TEMPLATE.read_text(encoding="utf-8"))
        self.assertRegex(text, r"""(?m)curl .*--proto '=https' -- "\$url"$""")


if __name__ == "__main__":
    unittest.main()
