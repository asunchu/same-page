#!/usr/bin/env python3
"""A live board that an agent and a person both change while they talk.

  board.py serve [port]      show the board at http://127.0.0.1:8940
  board.py read              print the board and the person's edits since the last read
  board.py step SENTENCE OPS apply a JSON list of changes as one step

Changes: {"op":"title","text":..}
         {"op":"put","id":..,"text":..,"note":..,"kind":"problem|idea|question|decided","at":[col,row],"in":parent}
         {"op":"link","from":..,"to":..,"label":..}  {"op":"unlink","from":..,"to":..}
         {"op":"remove","id":..}  {"op":"view","in":parent or null}
Only the fields given in "put" change. Cards never move unless "at" is given.
"""
import contextlib, fcntl, json, os, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = Path(os.environ.get("BOARD_DIR", HERE / "state"))
KINDS = ("problem", "idea", "question", "decided")
EMPTY = {"steps": [], "edits": [], "board": {"title": "", "view": None, "cards": {}, "links": []}}


@contextlib.contextmanager
def store(write=False):
    STATE.mkdir(parents=True, exist_ok=True)
    path = STATE / "board.json"
    with open(STATE / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = json.loads(path.read_text()) if path.exists() else json.loads(json.dumps(EMPTY))
        yield data
        if write:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
            tmp.replace(path)


def free_cell(cards, parent):
    taken = {tuple(c["at"]) for c in cards.values() if c["in"] == parent}
    return next([c, r] for r in range(99) for c in range(3) if (c, r) not in taken)


def change(board, op):
    cards, kind = board["cards"], op["op"]
    if kind == "title":
        board["title"] = str(op["text"])
    elif kind == "put":
        cid = str(op["id"])
        old = cards.get(cid)
        parent = op.get("in", old["in"] if old else None)
        if parent is not None and (parent not in cards or parent == cid):
            raise ValueError(f"no such parent card: {parent}")
        card = dict(old) if old else {"text": "", "note": "", "kind": "idea", "in": parent, "at": None}
        card.update({k: str(op[k]) for k in ("text", "note") if k in op})
        if op.get("kind", card["kind"]) not in KINDS:
            raise ValueError(f"kind must be one of {KINDS}")
        card["kind"], card["in"] = op.get("kind", card["kind"]), parent
        if not card["text"].strip():
            raise ValueError("a card needs text")
        before = card["at"]
        if "at" in op:
            col, row = (int(n) for n in op["at"])
            if not (0 <= col < 12 and 0 <= row < 99):
                raise ValueError("position is outside the board")
            card["at"] = [col, row]
            for other_id, other in cards.items():
                if other_id != cid and other["in"] == parent and other["at"] == card["at"]:
                    other["at"] = before or free_cell({**cards, cid: card}, parent)
        elif before is None or (old and old["in"] != parent):
            card["at"] = free_cell({k: v for k, v in cards.items() if k != cid}, parent)
        cards[cid] = card
    elif kind == "link":
        a, b = op["from"], op["to"]
        if a not in cards or b not in cards:
            raise ValueError(f"cannot link {a} to {b}")
        board["links"] = [l for l in board["links"] if (l["from"], l["to"]) != (a, b)]
        board["links"].append({"from": a, "to": b, "label": str(op.get("label", ""))})
    elif kind == "unlink":
        board["links"] = [l for l in board["links"] if (l["from"], l["to"]) != (op["from"], op["to"])]
    elif kind == "remove":
        gone = {op["id"]}
        while more := {i for i, c in cards.items() if c["in"] in gone} - gone:
            gone |= more
        for i in gone:
            cards.pop(i, None)
        board["links"] = [l for l in board["links"] if l["from"] in cards and l["to"] in cards]
        if board["view"] in gone:
            board["view"] = None
    elif kind == "view":
        if op.get("in") is not None and op["in"] not in cards:
            raise ValueError(f"no such card: {op['in']}")
        board["view"] = op.get("in")
    else:
        raise ValueError(f"unknown change: {kind}")


def step(who, say, ops):
    """Apply every change or none, and keep a full copy so the idea can be replayed."""
    with store(write=True) as data:
        board = json.loads(json.dumps(data["board"]))
        for op in ops:
            change(board, op)
        touched = [op["id"] for op in ops if op["op"] == "put"]
        data["board"] = board
        data["steps"].append({"who": who, "say": say, "touched": touched, "board": board})
        if who == "you":
            data["edits"] += ops
        return len(data["steps"])


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, kind="application/json"):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        """Refuse other websites: they must not read or change the board."""
        host = f"127.0.0.1:{self.server.server_port}"
        return self.headers.get("Host") == host and self.headers.get("Origin", f"http://{host}") == f"http://{host}"

    def do_GET(self):
        if not self.local():
            return self.send(403, {"error": "local use only"})
        if self.path == "/":
            return self.send(200, (HERE / "board.html").read_bytes(), "text/html; charset=utf-8")
        if self.path.startswith("/state?have="):
            with store() as data:
                steps, waiting = data["steps"], len(data["edits"])
            have = self.path.split("=")[1]
            same = have == str(len(steps))
            return self.send(200, {"count": len(steps), "waiting": waiting, "steps": None if same else steps})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if not self.local() or self.headers.get("Content-Type") != "application/json":
            return self.send(403, {"error": "local use only"})
        try:
            size = int(self.headers.get("Content-Length", 0))
            if self.path != "/edit" or size > 100_000:
                raise ValueError("bad request")
            body = json.loads(self.rfile.read(size))
            self.send(200, {"count": step("you", str(body["say"]), body["ops"])})
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            self.send(400, {"error": str(e)})

    def log_message(self, *_):
        pass


def main(args):
    if args[:1] == ["serve"]:
        port = int(args[1]) if len(args) > 1 else 8940
        print(f"Board: http://127.0.0.1:{port}", flush=True)
        ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
    elif args == ["read"]:
        with store(write=True) as data:
            print(json.dumps({"your_persons_edits": data["edits"], "board": data["board"]}, ensure_ascii=False, indent=1))
            data["edits"] = []
    elif args[:1] == ["step"] and len(args) == 3:
        try:
            print("step", step("agent", args[1], json.loads(args[2])))
        except (ValueError, KeyError, TypeError) as e:
            sys.exit(f"Nothing changed: {e}")
        with store() as data:
            if data["edits"]:
                print("The person has edited the board. Run: board.py read")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
