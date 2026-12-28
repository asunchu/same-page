"""The link score: every reply that has a picture must end with a link that opens that picture."""
import os, socket, subprocess, sys, tempfile, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evals"))
import climb, run


class LinkScore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0)); cls.port = s.getsockname()[1]
        cls.sp = run.load_server(ROOT / "plugin")
        cls.sp.STORE = Path(cls.tmp.name)
        cls.sp.draw("mine", {"say": "x", "form": "map", "items": "a: One"})
        cls.sp.draw("other", {"say": "x", "form": "map", "items": "b: Two"})
        cls.server = subprocess.Popen([sys.executable, str(ROOT / "plugin/server/same_page.py"), "serve"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                      env={**os.environ, "SAME_PAGE_DIR": cls.tmp.name, "SAME_PAGE_PORT": str(cls.port)})
        cls.server.stdout.readline()

    @classmethod
    def tearDownClass(cls):
        cls.server.terminate(); cls.server.wait(5); cls.server.stdout.close(); cls.tmp.cleanup()

    def check(self, reply, count=1):
        return run.link_state(reply, "mine", count)

    def test_a_link_on_the_last_line_that_opens_the_picture_is_good(self):
        link = f"http://127.0.0.1:{self.port}/b/mine"
        self.assertEqual(self.check(f"Pots fit better.\n\n{link}"), "good")
        self.assertEqual(self.check(f"Pots fit better.\n[Open the picture]({link})\n"), "good")

    def test_each_way_to_fail_has_a_name(self):
        base = f"http://127.0.0.1:{self.port}/b/"
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0)); closed = s.getsockname()[1]
        self.assertEqual(self.check("Pots fit better."), "missing")
        self.assertEqual(self.check(f"{base}mine\nPots fit better."), "not last")
        self.assertEqual(self.check(f"Yes.\n{base}other"), "wrong picture")
        self.assertEqual(self.check(f"Yes.\n{base}min"), "wrong picture")   # the page answers for any name, so this one opens an empty board
        self.assertEqual(self.check(f"Yes.\nhttp://127.0.0.1:{closed}/b/mine"), "does not open")

    def test_no_picture_needs_no_link(self):
        self.assertIsNone(self.check("Hello!", 0))
        self.assertEqual(self.check(f"Hello!\nhttp://127.0.0.1:{self.port}/b/mine", 0), "no picture yet")

    def test_the_score_counts_only_replies_that_have_a_picture(self):
        self.assertEqual(run.link_score([{"link": None}, {"link": "good"}, {"link": "missing"}]), .5)
        self.assertEqual(run.link_score([{"link": None}]), 1)

    def test_a_candidate_that_loses_links_never_wins(self):
        old = {"total": .90, "cost": 1, "link": 1}
        self.assertTrue(climb.better({"total": .95, "cost": 1, "link": 1}, old))
        self.assertFalse(climb.better({"total": .95, "cost": 1, "link": .9}, old))
        self.assertFalse(climb.better({"total": .90, "cost": .5, "link": .9}, old))


if __name__ == "__main__":
    unittest.main()
