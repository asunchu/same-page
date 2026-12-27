"""Run: python3 -m unittest discover tests"""
import io, contextlib, json, os, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path

os.environ["SAME_PAGE_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).parent.parent / "plugin" / "server"))
import same_page as sp
from unittest import mock

sp.START = .1   # most tests have no page to wait for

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
    """The link goes out only for a page that this account serves."""
    def first_draw(self, name, handler=None, ours=False):
        fake = sp.Server(("127.0.0.1", 0), handler or sp.Page)
        old, sp.PORT, sp.START = sp.PORT, fake.server_port, 2.0
        threading.Thread(target=fake.serve_forever, daemon=True).start()
        if ours:
            threading.Thread(target=sp.host_page, daemon=True).start()
        try:
            return sp.draw(name, {"say": "Hello.", "items": [A]}), fake.server_port
        finally:
            sp.PORT, sp.START = old, .1
            fake.shutdown(); fake.server_close()

    def test_every_draw_and_every_message_gives_the_link(self):
        server = sp.Server(("127.0.0.1", 0), sp.Page)
        old, sp.PORT, sp.START = sp.PORT, server.server_port, 2.0
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def remind(board):
            event = io.StringIO(json.dumps({"session_id": board, "hook_event_name": "UserPromptSubmit"}))
            with mock.patch("sys.stdin", event), contextlib.redirect_stdout(io.StringIO()) as out:
                sp.hook()
            return out.getvalue()

        try:
            self.assertNotIn("/b/", remind("again"))   # no picture yet
            for n in range(3):
                self.assertIn(f":{sp.PORT}/b/again", sp.draw("again", {"say": "Hello.", "items": f"c{n}: Card {n}"}))
            self.assertIn(f":{sp.PORT}/b/again", remind("again"))
        finally:
            sp.PORT, sp.START = old, .1
            server.shutdown(); server.server_close()

    class Old(sp.Page):
        def do_GET(self):
            self.send(404, {"error": "not found"})

    class Slow(sp.Page):
        def do_GET(self):
            for _ in range(60):
                try:
                    self.wfile.write(b"H"); time.sleep(.1)
                except OSError:
                    return

    def test_own_server_gives_the_link(self):
        out, port = self.first_draw("mine")
        self.assertIn(f":{port}/b/mine", out)

    def test_other_server_does_not_get_the_link(self):
        self.assertNotIn("/b/fake", self.first_draw("fake", self.Old)[0])

    def test_slow_server_cannot_hold_up_the_board(self):
        start = time.monotonic()
        self.assertNotIn("/b/slow", self.first_draw("slow", self.Slow)[0])
        self.assertLess(time.monotonic() - start, 4)

    def test_moves_past_an_older_version(self):
        out, port = self.first_draw("past", self.Old, ours=True)
        self.assertIn("/b/past", out)
        self.assertNotIn(f":{port}/", out)


class Package(unittest.TestCase):
    """Codex copies the whole plugin folder, then reads all of it each time it lists hooks. A large folder once took a minute,
    and Codex voice gave up waiting."""
    def test_an_install_takes_only_the_plugin(self):
        repo = Path(__file__).resolve().parent.parent
        source = json.loads((repo / ".claude-plugin" / "marketplace.json").read_text())["plugins"][0]["source"]
        folder = (repo / source).resolve()
        self.assertNotEqual(folder, repo, "an install would copy the whole project, with node_modules and worktrees")
        self.assertEqual({f.name for f in folder.iterdir()} - {".DS_Store"},
                         {".claude-plugin", ".codex-plugin", "LICENSE", "hooks", "instructions.md", "reminder.md", "server", "web"})
        self.assertLess(sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()), 15e6)

if __name__ == "__main__":
    unittest.main()
