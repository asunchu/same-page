"""Run: python3 -m unittest discover tests"""
import json, os, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path

os.environ["SAME_PAGE_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).parent.parent / "server"))
import same_page as sp

A, B = {"id": "a", "text": "A"}, {"id": "b", "text": "B"}


class Board(unittest.TestCase):
    def setUp(self):
        self.name = self.id().split(".")[-1]

    def draw(self, **args):
        return sp.draw(self.name, {"say": "Hello.", **args})

    def board(self):
        with sp.store(self.name) as d:
            return d["board"]

    def test_bad_change_changes_nothing(self):
        self.draw(items=[A])
        before = self.board()
        for bad in ({"items": [B], "links": [{"from": "b", "to": "zz"}]}, {"form": "nope"}, {"items": [{"id": "x"}]},
                    {"items": [{"id": "x", "text": "y" * 90}]}, {"level": "zz"}, {"form": "compare", "items": [B]}, {}):
            with self.assertRaises(sp.Refused):
                self.draw(**bad)
        self.assertEqual(before, self.board())

    def test_cards_stay_put_when_more_arrive(self):
        self.draw(items=[A, B], links=[{"from": "a", "to": "b"}])
        at = self.board()["cards"]["a"]["at"]
        self.draw(items=[{"id": "c", "text": "C"}], links=[{"from": "a", "to": "c"}])
        cards = self.board()["cards"]
        self.assertEqual(at, cards["a"]["at"])
        self.assertEqual(3, len({tuple(c["at"]) for c in cards.values()}))

    def test_person_edits_reach_the_agent_once(self):
        self.draw(items=[A, B])
        sp.edit(self.name, {"level": "", "moved": {"a": [10, 20]}, "texts": {"b": "Better\nmore detail"}, "linked": [{"from": "a", "to": "b"}]})
        out = self.draw(items=[{"id": "c", "text": "C"}])
        self.assertIn("“B” to “Better”", out)
        self.assertNotIn("Better”", self.draw(items=[{"id": "d", "text": "D"}]))
        self.assertEqual([10, 20], self.board()["cards"]["a"]["pos"])

    def test_removing_a_card_removes_what_is_inside(self):
        self.draw(items=[A, B], links=[{"from": "a", "to": "b"}])
        self.draw(level="a", form="workflow", items=[{"id": "in1", "text": "Inside"}])
        self.draw(remove=["a"])
        b = self.board()
        self.assertEqual((["b"], [], ""), (list(b["cards"]), b["links"], b["view"]))

    def test_pictures_stack_and_keep_the_old_one(self):
        self.draw(form="compare", items=[{**A, "lane": "Rent", "row": "Cost"}])
        self.draw(form="timeline", title="Plan", items=[{"id": "a", "text": "Another A"}, B], links=[{"from": "a", "to": "b"}])
        b = self.board()
        self.assertEqual((["pic2", ""], "pic2"), (b["stack"], b["view"]))
        self.assertEqual(("A", "Another A"), (b["cards"]["a"]["text"], b["cards"]["pic2.a"]["text"]))
        self.draw(items=[{"id": "a", "text": "Later A"}])                                   # stays in the picture being discussed
        self.draw(form="compare", items=[{"id": "a", "text": "Old A", "lane": "Rent", "row": "Cost"}])   # goes back to the old one
        b = self.board()
        self.assertEqual(("Old A", "Later A", ""), (b["cards"]["a"]["text"], b["cards"]["pic2.a"]["text"], b["view"]))
        self.draw(form="map", redraw=True)
        self.assertEqual(2, len(self.board()["stack"]))

    def test_chart_screen_and_changes(self):
        with self.assertRaises(sp.Refused):
            self.draw(form="chart", items=[A])
        self.draw(form="chart", items=[{**A, "value": 3}])
        self.draw(form="screen", html="<h1>Hi</h1>")
        self.draw(form="architecture", items=[{**A, "change": "going"}])
        self.assertEqual(3, len(self.board()["stack"]))
        self.assertIn("change: going", sp.read(self.name))

    def test_redraw_checks_every_card(self):
        self.draw(items=[A, B])
        for form in ("chart", "compare"):
            with self.assertRaises(sp.Refused):
                self.draw(form=form, redraw=True, items=[{**A, "value": 1, "lane": "x", "row": "y"}])

    def test_new_cards_avoid_moved_ones(self):
        self.draw(items=[A, B], links=[{"from": "a", "to": "b"}])
        sp.edit(self.name, {"moved": {"b": [300, 180]}})
        self.draw(items=[{"id": i, "text": i} for i in "dfg"], links=[{"from": "a", "to": "d"}, {"from": "a", "to": "f"}])
        self.assertNotIn([1, 1], [c["at"] for i, c in self.board()["cards"].items() if i in "dfg"])

    def test_repeats(self):
        self.draw(form="sequence", items=[A, B], links=[{"from": "a", "to": "b", "label": "Ask"}, {"from": "b", "to": "a", "label": "Late"}, {"from": "a", "to": "b", "label": "Ask"}])
        self.assertEqual(3, len(self.board()["links"]))
        n = sp.edit(self.name, {"moved": {"a": [5, 5]}})
        self.assertEqual(n, sp.edit(self.name, {"moved": {"a": [5, 5]}}))

    def test_many_cards_and_wrong_types(self):
        self.draw(items=[{"id": f"c{i}", "text": "x"} for i in range(130)])
        for bad in ({"remove": "c1"}, {"items": "c1"}, {"links": ["a"]}):
            with self.assertRaises(sp.Refused):
                self.draw(**bad)
        self.assertEqual(130, len(self.board()["cards"]))

    def test_hook_and_mcp(self):
        run = lambda args, text: subprocess.run([sys.executable, sp.__file__, *args], input=text, capture_output=True, text=True, env={**os.environ, "SAME_PAGE_PORT": "8977"}).stdout
        out = json.loads(run(["hook"], json.dumps({"session_id": "s1", "hook_event_name": "UserPromptSubmit"})))
        self.assertIn("Board id: s1", out["hookSpecificOutput"]["additionalContext"])
        calls = [("initialize", {}), ("tools/list", {}), ("tools/call", {"name": "draw", "arguments": {"board": "s1", "say": "Hi.", "items": [A]}}), ("tools/call", {"name": "draw", "arguments": {"board": "../x", "say": "Hi."}})]
        got = [json.loads(l)["result"] for l in run([], "\n".join(json.dumps({"jsonrpc": "2.0", "id": i, "method": m, "params": p}) for i, (m, p) in enumerate(calls))).splitlines()]
        self.assertEqual(["draw", "look"], [t["name"] for t in got[1]["tools"]])
        self.assertEqual([False, True], [got[2]["isError"], got[3]["isError"]])


class Ids(unittest.TestCase):
    def test_codex_sessions_from_the_same_minute_stay_apart(self):
        a, b = "01a2aa90-9a1b-79f1-bd79-9c8b383d4759", "01a2aa90-9b2c-7abc-8d79-1c2b383d4751"
        for name in (a, b):
            sp.draw(name, {"say": "Hello.", "items": [A]})
        self.assertNotEqual(sp.short_id(a), sp.short_id(b))
        self.assertEqual([a, b], [sp.full_id(sp.short_id(x)) for x in (a, b)])

    def test_claude_ids_stay_short(self):
        c = "be5b6b74-4486-495a-a2b4-a3428aaf9f24"
        sp.draw(c, {"say": "Hello.", "items": [A]})
        self.assertEqual("be5b6b74", sp.short_id(c)); self.assertEqual(c, sp.full_id("be5b6b74"))


class Link(unittest.TestCase):
    """The link goes out only when this account's own server holds the port."""
    def first_draw(self, handler, name):
        server = sp.Server(("127.0.0.1", 0), handler)
        old, sp.PORT = sp.PORT, server.server_port
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            return sp.draw(name, {"say": "Hello.", "items": [A]})
        finally:
            sp.PORT = old
            server.shutdown(); server.server_close()

    def test_own_server_gives_the_link(self):
        self.assertIn("/b/mine", self.first_draw(sp.Page, "mine"))

    def test_slow_server_cannot_hold_up_the_board(self):
        class Slow(sp.Page):
            def do_GET(self):
                for _ in range(60):
                    try:
                        self.wfile.write(b"H"); time.sleep(.1)
                    except OSError:
                        return
        start = time.monotonic()
        self.assertNotIn("/b/slow", self.first_draw(Slow, "slow"))
        self.assertLess(time.monotonic() - start, 4)

    def test_other_server_does_not_get_the_link(self):
        class Fake(sp.Page):
            def do_GET(self):
                self.send(200, b"0" * 64, "text/plain")
        out = self.first_draw(Fake, "fake")
        self.assertNotIn("/b/fake", out)
        self.assertIn("port", out)


if __name__ == "__main__":
    unittest.main()
