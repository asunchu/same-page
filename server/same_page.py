#!/usr/bin/env python3
"""Same Page: one picture that grows while a person and an agent talk.

  same_page.py            MCP server over stdio. It also serves the board page.
  same_page.py serve      only the board page
  same_page.py hook       Claude Code hook: reads the event on stdin, prints context

Boards are JSON files in ~/.same-page/boards (or $SAME_PAGE_DIR). It needs only Python 3.9+.
"""
import contextlib, fcntl, hashlib, hmac, http.client, json, os, re, secrets, sys, threading, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
STORE = Path(os.environ.get("SAME_PAGE_DIR", Path.home() / ".same-page" / "boards"))
PORT = int(os.environ.get("SAME_PAGE_PORT", 8940))
FORMS = ("map", "workflow", "architecture", "sequence", "compare", "timeline", "chart", "screen", "sketch")
KINDS = ("idea", "problem", "question", "decided", "choice", "store", "outside")
CHANGES = ("", "new", "changed", "going")
SHAPES = ("rectangle", "ellipse", "diamond", "text", "line", "arrow")
MAX_STEPS, CROWDED, MAX_HTML = 400, 9, 60_000
EMPTY = {"count": 0, "edits": [], "board": {"title": "", "view": "", "stack": [""], "levels": {}, "cards": {}, "links": []}}


class Refused(ValueError):
    """The request is wrong. The message tells the agent how to fix it."""


# ---------- Storage ----------

def safe_id(board):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", str(board)):
        raise Refused("ids must use only letters, numbers, - and _")
    return str(board)


@contextlib.contextmanager
def store(board, write=False):
    STORE.mkdir(parents=True, exist_ok=True, mode=0o700)
    STORE.chmod(0o700)   # a board's id is its only key, so other accounts on this computer must not see the names
    path = STORE / f"{safe_id(board)}.json"
    with open(STORE / f".{board}.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = json.loads(path.read_text()) if path.exists() else json.loads(json.dumps(EMPTY))
        yield data
        if write:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False))
            tmp.replace(path)


# ---------- Changing a board ----------

def text(value, name, limit):
    value = " ".join(str(value or "").split())
    if len(value) > limit * 1.5:   # a little over is fine: a retry costs the person more than a long label
        raise Refused(f"{name} is {len(value)} characters. The limit is {limit}. Shorten it: {value[:40]}…")
    return value


def level_of(b, level):
    """A level is the inside of a card, or one of the pictures stacked on the page."""
    level = level or ""
    if level not in b["stack"] and level not in b["cards"]:
        raise Refused(f"no card called {level} to draw inside")
    return level, b["levels"].setdefault(level, {"form": "map", "title": "", "shapes": [], "yours": []})


def named(b, level, cid):
    """Two pictures may use the same id for different cards. The later one is stored as PICTURE.ID."""
    cid = safe_id(str(cid).removeprefix(f"{level}."))
    c = b["cards"].get(cid)
    return cid if level is None or (c and c["in"] == level) or (not c and f"{level}.{cid}" not in b["cards"]) else f"{level}.{cid}"


def choose(b, args):
    """Which picture this change belongs to. A new kind of picture goes on top, and the older ones stay."""
    form, now = args.get("form"), b["view"] if b["view"] in b["stack"] else b["stack"][0]
    if args.get("level"):
        return args["level"]
    if args.get("redraw") or not b["levels"].get(now):
        return now
    used = {str(i.get("id")) for i in args.get("items") or []} | {str(l.get(k)) for l in args.get("links") or [] for k in ("from", "to")}
    used |= {str(i) for i in args.get("remove") or []}
    order = [now] + [p for p in b["stack"] if p != now]
    fits = [p for p in order if not form or b["levels"][p]["form"] == form]
    known = [p for p in fits if any(b["cards"].get(k, {}).get("in") == p for i in used for k in (i, f"{p}.{i}"))]
    if known or now in fits:
        return now if now in known or not known else known[0]
    if not on_level(b, now) and not b["levels"][now]["shapes"] and not b["levels"][now].get("html"):
        return now
    new = f"pic{len(b['stack']) + 1}"
    b["stack"].insert(0, new)
    return new


def on_level(b, level):
    return {i: c for i, c in b["cards"].items() if c["in"] == level}


def remove(b, cid):
    gone = {cid}
    while more := {i for i, c in b["cards"].items() if c["in"] in gone} - gone:
        gone |= more
    for i in gone:
        b["cards"].pop(i, None)
        b["levels"].pop(i, None)
    b["links"] = [l for l in b["links"] if l["from"] in b["cards"] and l["to"] in b["cards"]]
    if b["view"] in gone:
        b["view"] = ""


def link(b, a, z, label, sequence=False):
    cards = b["cards"]
    for end in (a, z):
        if end not in cards:
            raise Refused(f"cannot link to {end}, because there is no card with that id")
    if cards[a]["in"] != cards[z]["in"]:
        raise Refused(f"{a} and {z} are on different levels, so they cannot be linked")
    if a == z and not sequence:
        raise Refused(f"{a} cannot link to itself")
    label = text(label, "a link label", 40)
    if sequence:   # the same message may be sent twice, so only an exact resend is ignored
        if b["links"] and b["links"][-1] == {"from": a, "to": z, "label": label}:
            return
    else:
        for l in b["links"]:
            if (l["from"], l["to"]) == (a, z):
                l["label"] = label or l["label"]
                return
    b["links"].append({"from": a, "to": z, "label": label})


def unlink(b, a, z):
    keep = [l for l in b["links"] if (l["from"], l["to"]) != (a, z)]
    changed, b["links"] = len(keep) != len(b["links"]), keep
    return changed


def place(b, level, form):
    """Give cards a grid cell. In a map, cards that already have a cell never move."""
    cards = on_level(b, level)
    links = [l for l in b["links"] if l["from"] in cards and l["to"] in cards]
    if form == "workflow":
        done, taken = {}, set()
        for cid in cards:
            before = [done[l["from"]] for l in links if l["to"] == cid and l["from"] in done]
            row = 1 + max((r for _, r in before), default=-1 if not done else max(r for _, r in done.values()))
            col = before[0][0] if before else 0
            while (col, row) in taken:
                col += 1
            done[cid] = (col, row)
            taken.add((col, row))
            cards[cid]["at"] = [col, row]
    elif form == "map":
        taken = {tuple(c["at"]) for c in cards.values() if c.get("at") and not c.get("pos")}
        for x, y in (c["pos"] for c in cards.values() if c.get("pos")):   # a moved card can cover several cells
            taken |= {(int((x + dx) // 300), int((y + dy) // 180)) for dx in (-60, 220) for dy in (-60, 100)}
        for cid, c in cards.items():
            if c.get("at"):
                continue
            near = [cards[o]["at"] for l in links for o in (l["from"], l["to"])
                    if cid in (l["from"], l["to"]) and o != cid and cards[o].get("at")]
            free = [(x, y) for y in range(len(cards) + 40) for x in range(3) if (x, y) not in taken]
            if near:
                nx, ny = near[0]
                free.sort(key=lambda p: (abs(p[0] - nx) + abs(p[1] - ny), p[1] < ny, p[0] < nx))
            c["at"] = list(free[0])
            taken.add(free[0])


# ---------- Short input ----------
# Cards, links and shapes may be plain lines instead of objects. Fewer words to write means a faster picture.

PART = re.compile(r"(text|note|kind|lane|row|value|change)\s*[=:]\s*(.*)", re.S)


def slug(name):
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", str(name)).strip("-")[:80]


def entries(value):
    """Objects stay as they are. Text becomes its lines."""
    if isinstance(value, str) and value.lstrip().startswith("[{"):
        with contextlib.suppress(ValueError):
            value = json.loads(value)
    for v in value if isinstance(value, list) else [value]:
        if isinstance(v, str):
            yield from (line for l in v.splitlines() if (line := re.sub(r"^[-*•]\s+", "", l.strip())))
        else:
            yield v


def card_lines(value):
    """`id: text | note | problem | new | value=3`. A line `# name` sets the lane of the cards below it."""
    lane, out = None, []
    for line in entries(value):
        if not isinstance(line, str):
            out.append(line)
            continue
        if line.startswith("#"):
            lane = " ".join(line.lstrip("#").split())
            continue
        head, *parts = (x.strip() for x in line.split("|"))
        key, _, words = head.partition(": ") if ": " in head else head.partition(":")
        item, notes = {"id": key.strip()}, []
        if words.strip():
            item["text"] = words.strip()
        if lane:
            item["lane"] = lane
        for x in filter(None, parts):
            if m := PART.fullmatch(x):
                item[m[1]] = m[2]
            elif x.lower() in KINDS:
                item["kind"] = x.lower()
            elif x.lower() in CHANGES:
                item["change"] = x.lower()
            else:
                notes.append(x)
        if notes:
            item["note"] = "; ".join(notes)
        if "value" in item:
            number = re.search(r"-?\d+(\.\d+)?", item["value"].replace(",", ""))
            if not number:
                raise Refused(f"value must be a plain number, in: {line[:60]}")
            item["value"] = float(number[0])
        item["cell"] = bool(lane) and "row" not in item
        out.append(item)
    return out


def link_lines(value):
    """`a > b: label`, or a chain `a > b > c`. A label on a chain belongs to its last link."""
    out = []
    for line in entries(value):
        if not isinstance(line, str):
            out.append(line)
            continue
        path, _, label = line.partition(":")
        ends = [slug(e) for e in re.split(r"-*>|→", path)]
        if len(ends) < 2 or not all(ends):
            raise Refused(f"write a link as: a > b: label. Not: {line[:60]}")
        out += [{"from": a, "to": z, "label": label.strip() if i == len(ends) - 2 else ""} for i, (a, z) in enumerate(zip(ends, ends[1:]))]
    return out


def shape_lines(value):
    """`id: rectangle x y w h | text`. A line or arrow has x y x2 y2."""
    out = []
    for line in entries(value):
        if not isinstance(line, str):
            out.append(line)
            continue
        m = re.fullmatch(r"([^:|]+):\s*([a-z]+)((?:[\s,]+-?\d+(?:\.\d+)?(?=[\s,|]|$)){2,4})[\s,]*\|?\s*(.*)", line)
        if not m:
            raise Refused(f"write a shape as: id: rectangle x y w h | text. Not: {line[:60]}")
        keys = ("x", "y", "x2", "y2") if m[2] in ("line", "arrow") else ("x", "y", "w", "h")
        out.append({"id": slug(m[1]), "type": m[2], "text": m[4], **dict(zip(keys, map(float, re.findall(r"-?\d+(?:\.\d+)?", m[3]))))})
    return out


def name_cells(b, args):
    """In compare, a line under `# option` starts with the row name. Find that cell's card, or give it an id."""
    now = b["view"] if b["view"] in b["stack"] else b["stack"][0]
    at = args.get("level") or now
    compare = (args.get("form") or b["levels"].get(at, {}).get("form")) == "compare"
    look_in = [at] if args.get("level") or args.get("redraw") else [now] + [p for p in b["stack"] if p != now]
    same, made = lambda s: " ".join(str(s).split()).lower(), {}
    for item in args.get("items") or []:
        if not isinstance(item, dict) or "cell" not in item:
            continue
        cell, key = item.pop("cell") and compare, item["id"]
        lane = same(item.get("lane", ""))
        here = [(i, c) for p in look_in for i, c in on_level(b, p).items() if same(c["lane"]) == lane]
        if not cell or any(slug(key) in (i, i.rpartition(".")[2]) for i, _ in here):
            item["id"] = slug(key)
            continue
        rows = {same(c["row"]): c["row"] for p in look_in for c in on_level(b, p).values()}
        item["row"], place_ = rows.get(same(key), key), (lane, same(key))   # keep one spelling, so it stays one row
        cid = made.get(place_) or next((i for i, c in here if same(c["row"]) == place_[1]), None)
        if not cid:
            cid = base = slug(f"{lane}-{key}".replace(".", "-")).lower()[:60] or "cell"
            n = 1
            while cid in b["cards"] or cid in made.values():
                n += 1
                cid = f"{base}-{n}"
        item["id"] = made[place_] = cid


def cells_called(b, level, names):
    """In compare, `remove` also takes an option, a row, or `option: row`."""
    out = []
    for name in names:
        found = [i for i, c in on_level(b, level).items() if str(name) in (c["lane"], c["row"], f"{c['lane']}: {c['row']}")]
        out += found if found and str(name) not in b["cards"] and b["levels"][level]["form"] == "compare" else [name]
    return list(dict.fromkeys(out))


def full_id(board):
    """The hook gives the agent a short piece of a long session id. Its lock file has the full one."""
    if re.fullmatch(r"[0-9a-f]{8}|[0-9a-f]{12}", board) and not (STORE / f"{board}.json").exists():
        found = sorted(STORE.glob(f".{board}-*.lock" if len(board) == 8 else f".*-{board}.lock"), key=lambda p: p.stat().st_mtime)
        if found:
            return found[-1].name[1:-len(".lock")]
    return board


def short_id(board):
    """Claude Code ids are random from the start. Codex ids start with the time, so use their random end."""
    if m := re.fullmatch(r"([0-9a-f]{8})-[0-9a-f]{4}-([0-9a-f])[0-9a-f]{3}-[0-9a-f]{4}-([0-9a-f]{12})", board):
        return m[1] if m[2] == "4" else m[3]
    return board


def draw(board, args):
    """The agent's change. Everything applies, or nothing does."""
    say = text(args.get("say"), "say", 140)
    if not say:
        raise Refused("say is required: one short sentence about this change")
    args = dict(args)
    for key, lines in (("items", card_lines), ("links", link_lines), ("unlink", link_lines), ("shapes", shape_lines)):
        if isinstance(args.get(key), (str, list)):
            args[key] = lines(args[key])
    for key, kind in (("items", dict), ("links", dict), ("unlink", dict), ("shapes", dict), ("remove", (str, int))):
        if not isinstance(args.get(key) or [], list) or not all(isinstance(i, kind) for i in args.get(key) or []):
            raise Refused(f"{key} must be a list" + (" of objects" if kind is dict else " of card ids"))
    with store(board, write=True) as data:
        b = json.loads(json.dumps(data["board"]))
        old = json.dumps(b, sort_keys=True)
        name_cells(b, args)
        level, info = level_of(b, choose(b, args))
        if args.get("title"):
            info["title"] = text(args["title"], "title", 40)
            b["title"] = b["title"] or info["title"]
        for cid in cells_called(b, level, args.get("remove") or []):
            cid = named(b, level, cid) if named(b, level, cid) in b["cards"] else cid
            if cid not in b["cards"]:
                raise Refused(f"cannot remove {cid}, because there is no card with that id")
            remove(b, cid)
        form = args.get("form") or info["form"]
        if form not in FORMS:
            raise Refused(f"form must be one of: {', '.join(FORMS)}")
        if form != info["form"]:
            info["form"] = form
            for c in on_level(b, level).values():
                c["at"], c["pos"] = None, None
        touched = []
        for item in args.get("items") or []:
            cid = named(b, level, item.get("id", ""))
            was = b["cards"].get(cid)
            c = was or {"text": "", "note": "", "kind": "idea", "lane": "", "row": "", "in": level, "at": None, "pos": None}
            for key, limit in (("text", 48), ("note", 80), ("lane", 30), ("row", 30)):
                if key in item:
                    c[key] = text(item[key], key, limit)
            c["kind"] = item.get("kind", c["kind"])
            if c["kind"] not in KINDS:
                raise Refused(f"kind must be one of: {', '.join(KINDS)}")
            c["change"] = item.get("change", c.get("change", "")) or ""
            if c["change"] not in CHANGES:
                raise Refused("change must be new, changed or going. Leave it out for a part that stays as it is")
            if "value" in item:
                c["value"] = float(item["value"])
            if not c["text"]:
                raise Refused(f"card {cid} needs text")
            b["cards"][cid] = c
            touched.append(cid)
        for l in args.get("links") or []:
            link(b, named(b, level, l.get("from")), named(b, level, l.get("to")), l.get("label"), form == "sequence")
        for l in args.get("unlink") or []:
            if not unlink(b, named(b, level, l.get("from")), named(b, level, l.get("to"))):
                raise Refused(f"there is no link from {l.get('from')} to {l.get('to')}")
        for s in args.get("shapes") or []:
            if form != "sketch":
                raise Refused("shapes work only with form sketch. Use items for other forms")
            if s.get("type") not in SHAPES:
                raise Refused(f"shape type must be one of: {', '.join(SHAPES)}")
            sid = safe_id(s.get("id", ""))
            clean = {"id": sid, "type": s["type"], "text": text(s.get("text"), "text", 60)}
            for key in ("x", "y", "w", "h", "x2", "y2"):
                if key in s:
                    clean[key] = max(-5000, min(5000, float(s[key])))
            info["shapes"] = [o for o in info["shapes"] if o["id"] != sid] + [clean]
            touched.append(sid)
        if form in ("sketch", "screen") and args.get("items"):
            raise Refused("sketch uses shapes, and screen uses html, not items")
        if args.get("html"):
            if form != "screen":
                raise Refused("html works only with form screen")
            if len(str(args["html"])) > MAX_HTML:
                raise Refused("that screen is too large. Keep it to one small page")
            info["html"] = str(args["html"])
        here = on_level(b, level)
        if form == "chart" and (bad := [i for i, c in here.items() if "value" not in c]):
            raise Refused(f"in chart, each item needs a value, which is a plain number. Missing: {', '.join(bad)}")
        if form == "compare" and (bad := [i for i, c in here.items() if not (c["lane"] and c["row"])]):
            raise Refused(f"in compare, each item needs lane (the option) and row (what is compared). Missing: {', '.join(bad)}")
        place(b, level, form)
        b["view"] = level
        if json.dumps(b, sort_keys=True) == old:
            raise Refused("nothing would change. Send items, links, shapes, remove or a new form")
        data["board"] = b
        add_step(board, data, "agent", say, touched)
        edits, data["edits"] = data["edits"], []
        reply = ["Drawn."]
        first = data["count"] == 1
        n = len(on_level(b, level))
        if n > CROWDED and form not in ("compare", "sequence"):
            reply.append(f"This level now has {n} cards, which is crowded. Next time, group related cards inside one card.")
        if edits:
            reply.append("The person changed the board since your last look:\n- " + "\n- ".join(edits))
    # after the save, so that nothing on the port can hold up the board
    if port := our_port(None if first else .5):
        reply.insert(1, f"Picture: {url(board, port)} End your reply with this link." + (" The page is new, so also open it beside the conversation now if you can." if first else ""))
    elif first:
        reply.insert(1, f"The board is saved, but its page cannot be shown: other programs are using port {PORT} and the ones after it. "
                     "Tell the person once. Setting SAME_PAGE_PORT to another number fixes it.")
    return "\n".join(reply)


def add_step(board, data, who, say, touched):
    """History has its own file, so reading the current board stays quick however long the talk gets."""
    data["count"] += 1
    step = {"n": data["count"], "who": who, "say": say, "touched": touched, "board": data["board"]}
    with open(STORE / f"{board}.steps.jsonl", "a") as f:
        f.write(json.dumps(step, ensure_ascii=False) + "\n")


def steps_after(board, n):
    path = STORE / f"{board}.steps.jsonl"
    lines = path.read_text().splitlines()[-MAX_STEPS:] if path.exists() else []
    return [s for s in map(json.loads, lines) if s["n"] > n]


def edit(board, body):
    """The person's change, sent by the page."""
    with store(board, write=True) as data:
        b = json.loads(json.dumps(data["board"]))
        level = level_of(b, body.get("level"))[0]
        notes, touched = [], []
        name = lambda i: b["cards"][i]["text"]
        for cid, box in (body.get("moved") or {}).items():
            box = [round(float(v)) for v in box]
            if cid in b["cards"] and box != (b["cards"][cid].get("pos") or []) + (b["cards"][cid].get("size") or []):
                b["cards"][cid]["pos"], b["cards"][cid]["size"] = box[:2], box[2:] or None
                notes.append(f"moved “{name(cid)}”"); touched.append(cid)
        for cid, new in (body.get("texts") or {}).items():
            if cid in b["cards"]:
                was = name(cid)
                head, _, rest = str(new).strip().partition("\n")
                if (head, " ".join(rest.split())) == (was, b["cards"][cid]["note"]):
                    continue
                b["cards"][cid]["text"], b["cards"][cid]["note"] = head[:120] or was, " ".join(rest.split())[:200]
                notes.append(f"changed “{was}” to “{name(cid)}”" + (f", detail “{b['cards'][cid]['note']}”" if rest.strip() else ""))
                touched.append(cid)
        for l in body.get("linked") or []:
            if l["from"] in b["cards"] and l["to"] in b["cards"] and l["from"] != l["to"] and not any((o["from"], o["to"]) == (l["from"], l["to"]) for o in b["links"]):
                link(b, l["from"], l["to"], "")
                notes.append(f"linked “{name(l['from'])}” to “{name(l['to'])}”")
        for l in body.get("labels") or []:
            for o in b["links"]:
                if (o["from"], o["to"], o["label"]) == (l["from"], l["to"], l["was"]) and l["label"] != l["was"]:
                    o["label"] = str(l["label"])[:80]
                    notes.append(f"labelled the link from “{name(o['from'])}” to “{name(o['to'])}” as “{o['label']}”")
        for l in body.get("unlinked") or []:
            if l["from"] in b["cards"] and l["to"] in b["cards"] and unlink(b, l["from"], l["to"]):
                notes.append(f"removed the link from “{name(l['from'])}” to “{name(l['to'])}”")
        for cid in body.get("removed") or []:
            if cid in b["cards"]:
                notes.append(f"removed “{name(cid)}”"); remove(b, cid)
        if any(marks != b["levels"].get(k, {}).get("yours", []) for k, marks in (body.get("yours") or {}).items()):   # {picture: [Excalidraw elements]}
            if len(json.dumps(body["yours"])) > 1_500_000:
                raise Refused("that drawing is too large to save")
            for where, marks in body["yours"].items():
                level_of(b, where)[1]["yours"] = marks
            seen = [" ".join(str(s).split())[:160] for s in (body.get("summary") or [])][:20]
            notes.append("their own marks are now: " + ("; ".join(seen) if seen else "none"))
        if not notes:
            return data["count"]
        data["board"] = b
        where = f" (inside “{name(level)}”)" if level and level in b["cards"] else ""
        # Many small edits to the same thing matter only once.
        for n in notes:
            data["edits"] = [e for e in data["edits"] if e != n + where and not (n.startswith("their own") and e.startswith("their own") and e.endswith(where))]
            data["edits"].append(n + where)
        add_step(board, data, "you", "You " + notes[0] + "." if not notes[0].startswith("their") else "You drew on the board.", touched)
        return data["count"]


def outline(b):
    """The board in a few lines, so the agent can continue it."""
    if not b["cards"] and not any(l["shapes"] or l.get("html") for l in b["levels"].values()):
        return "The board is empty."
    out = [f"Title: {b['title'] or '(none)'}"]
    for level in b["stack"] + [l for l in b["levels"] if l not in b["stack"]]:
        info, cards = b["levels"].get(level), on_level(b, level)
        if not info:
            continue
        now = ", being discussed now" if level == b["view"] else ""
        out.append(f"{'Picture' if level in b['stack'] else 'Inside ' + level} {info['title']!r} — form: {info['form']}{now}")
        for i, c in cards.items():
            extra = "".join(f", {k}: {c[k]}" for k in ("lane", "row", "note", "change", "value") if c.get(k) not in (None, ""))
            out.append(f"  [{i}] {c['text']} ({c['kind']}{extra})")
        out += [f"  {l['from']} -> {l['to']}" + (f": {l['label']}" if l["label"] else "") for l in b["links"] if l["from"] in cards]
        out += [f"  shape [{s['id']}] {s['type']} {s['text']!r} " + " ".join(f"{k}={s[k]:g}" for k in ("x", "y", "w", "h", "x2", "y2") if k in s) for s in info["shapes"]]
        if info.get("html"):
            out.append("  screen html: " + info["html"][:2500])
    return "\n".join(out)


def read(board, clear=True):
    with store(board, write=clear) as data:
        edits = data["edits"]
        out = outline(data["board"])
        if edits:
            out = "The person changed the board since your last look:\n- " + "\n- ".join(edits) + "\n\n" + out
        if clear:
            data["edits"] = []
        return out


START = 2.0   # seconds to wait for the page to answer
PORTS = 10   # an older version, or another program, may hold the first ports


def url(board, port):
    return f"http://127.0.0.1:{port}/b/{board}"


def proof(port, nonce):
    """Only this account can read the secret, so only its own page server can answer correctly."""
    path = STORE / ".secret"
    with contextlib.suppress(FileExistsError):
        tmp = STORE / f".secret.{uuid.uuid4().hex}"
        tmp.touch(mode=0o600)
        tmp.write_text(secrets.token_hex(32))
        try:
            os.link(tmp, path)   # the first process wins, and nobody reads a half-written file
        finally:
            tmp.unlink()
    return hmac.new(path.read_text().encode(), f"{port}:{nonce}".encode(), hashlib.sha256).hexdigest()


def our_port(limit=None):
    """The port where this account's own page answers, or None. A board's address is its key, so check before giving it out.
    The check runs aside, because a hostile program could answer one byte at a time and never finish."""
    end, found = time.monotonic() + (limit or START), {}

    def ask(port):
        while time.monotonic() < end:
            nonce = secrets.token_hex(16)
            try:
                with contextlib.closing(http.client.HTTPConnection("127.0.0.1", port, timeout=1)) as c:
                    c.request("GET", f"/hello?n={nonce}")
                    if hmac.compare_digest(c.getresponse().read(200), proof(port, nonce).encode()):
                        found[port] = True
                    return
            except (OSError, http.client.HTTPException):
                time.sleep(.1)   # the page may still be starting

    for port in range(PORT, PORT + PORTS):
        threading.Thread(target=ask, args=(port,), daemon=True).start()
    while not found and time.monotonic() < end:
        time.sleep(.02)
    return min(list(found), default=None)


# ---------- Web page ----------

TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2"}


# A screen is code written by the agent. It runs with no identity, so it cannot read boards or reach any address.
SEALED = "sandbox allow-scripts allow-forms; default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; form-action 'none'; frame-ancestors 'self'; webrtc 'block'"


class Page(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def send(self, code, body, kind="application/json", policy=None):
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                     *([("Content-Security-Policy", policy)] if policy else [])):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        """Refuse other websites: they must not read or change a board."""
        host = f"127.0.0.1:{self.server.server_port}"
        return self.headers.get("Host") == host and self.headers.get("Origin", f"http://{host}") == f"http://{host}"

    def do_GET(self):
        if not self.local():
            return self.send(403, {"error": "local use only"})
        path, _, query = self.path.partition("?")
        try:
            if path == "/hello" and re.fullmatch(r"n=[0-9a-f]{32}", query):
                return self.send(200, proof(self.server.server_port, query[2:]).encode(), "text/plain")
            if re.fullmatch(r"/b/[A-Za-z0-9_-]{1,80}", path):
                return self.send(200, (WEB / "index.html").read_bytes(), TYPES[".html"])
            if m := re.fullmatch(r"/api/([A-Za-z0-9_-]{1,80})", path):
                have = int(query[5:]) if re.fullmatch(r"have=\d+", query) else 0
                with store(m[1]) as data:
                    count, waiting = data["count"], len(data["edits"])
                    steps = steps_after(m[1], have) if have != count else []
                return self.send(200, {"count": count, "waiting": waiting, "steps": steps})
            if m := re.fullmatch(r"/screen/([A-Za-z0-9_-]{1,80})/([A-Za-z0-9_.-]*)", path):
                if self.headers.get("Sec-Fetch-Dest", "iframe") != "iframe":   # only inside the board, never as a page of its own
                    return self.send(403, {"error": "open the board instead"})
                n = int(query[2:]) if re.fullmatch(r"n=\d+", query) else 0
                with store(m[1]) as data:
                    b = next((s["board"] for s in steps_after(m[1], n - 1) if s["n"] == n), data["board"])
                return self.send(200, b["levels"].get(m[2], {}).get("html", "").encode(), TYPES[".html"], SEALED)
            file = (WEB / "dist" / path.removeprefix("/dist/")).resolve()
            if path.startswith("/dist/") and file.is_relative_to(WEB / "dist") and file.is_file():
                return self.send(200, file.read_bytes(), TYPES.get(file.suffix, "application/octet-stream"))
        except (BrokenPipeError, ConnectionResetError):
            return
        self.send(404, {"error": "not found"})

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        m = re.fullmatch(r"/api/([A-Za-z0-9_-]{1,80})", self.path)
        if not self.local() or self.headers.get("Content-Type") != "application/json" or size > 2_000_000 or not m:
            self.close_connection = True
            return self.send(403, {"error": "refused"})
        try:
            self.send(200, {"count": edit(m[1], json.loads(self.rfile.read(size)))})
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            self.send(400, {"error": str(e)})

    def log_message(self, *_):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True


def host_page(wait=True):
    """Several sessions share one page. If the session that serves it ends, another takes over.
    When something else holds the port, use the next free one."""
    while True:
        if our_port(.5) is None:
            for port in range(PORT, PORT + PORTS):
                with contextlib.suppress(OSError):
                    server = Server(("127.0.0.1", port), Page)
                    if not wait:
                        print(f"Boards: http://127.0.0.1:{port}/b/NAME", flush=True)
                    server.serve_forever()
        if not wait:
            sys.exit("Same Page is already running, or no port is free.")
        time.sleep(2)


# ---------- MCP ----------

STR = {"type": "string"}
DRAW = {
    "name": "draw", "_meta": {"anthropic/alwaysLoad": True},
    "description": "Add to or change the shared picture beside this conversation. Send only what is new or different; everything else stays. "
                   "One call per message is enough. Positions are automatic, except in a sketch.\n"
                   "Example: form workflow, items \"order: Order arrives\\npack: Pack the box | by 3pm\\nlate: Van leaves early | problem\", "
                   "links \"order > pack > late\\nlate > order: try again\"",
    "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},   # it only draws on the person's own board
    "inputSchema": {"type": "object", "required": ["say"], "properties": {
        "board": {**STR, "description": "The board id given for this conversation. Leave out if none was given."},
        "say": {**STR, "description": "What this change shows, in under 10 words."},
        "title": {**STR, "description": "Short name, only when a picture starts."},
        "form": {"type": "string", "enum": list(FORMS), "description":
                 "map: ideas, needs, problems and how they relate; use it when unsure. workflow: steps, choices or causes in order. "
                 "architecture: parts of a software or technical system and how they connect, with lane as the layer. "
                 "sequence: who sends what to whom, with links as messages in order. compare: options side by side. "
                 "timeline: events or phases in order, with lane as the date or phase. chart: only to compare real numbers, one for every card; a plan with some prices is a map. "
                 "screen: a small working mock-up of an app or page, using html. sketch: a rough room, layout or shape, using shapes. "
                 "Leave out to continue the current picture. A different form with new ids starts a new picture on top. To return to an earlier picture, send its form and reuse its card ids."},
        "redraw": {"type": "boolean", "description": "Turn the current picture into this form instead of starting a new one."},
        "level": {**STR, "description": "Id of a card to draw inside, for detail about that card. Usually left out."},
        "items": {**STR, "description":
                  "Cards, one per line: `id: text | note`. The id is one short word. The note is optional. "
                  "Add `| problem`, or question, decided, choice, store or outside, when a card is one of these. "
                  "Add `| new`, `| changed` or `| going` only when changing something that exists already. "
                  "A line `# name` sets the lane for the cards below it. "
                  "chart: add `| value=12` to each card. "
                  "compare: put `# option`, then one line `what is compared: answer | note` for each row. Use the same row names under every option. "
                  "To update a card, repeat its id with only the parts that change, such as `pack: | changed`."},
        "links": {**STR, "description": "One per line: `a > b` or `a > b: label`. Join steps in one chain: `a > b > c`."},
        "unlink": {**STR, "description": "Links to remove: `a > b`"},
        "remove": {"type": "array", "items": STR, "description": "Card ids to remove. In compare, an option, a row, or `option: row`."},
        "html": {**STR, "description": "Only for screen. One small HTML page with short style and script. It cannot load anything from outside."},
        "shapes": {**STR, "description": "Only for sketch. One per line, in pixels, about 800 wide: `id: rectangle x y w h | text`. "
                                         "Also ellipse, diamond, `text x y | words`, and line or arrow as `x y x2 y2`. To change one, send its whole line."},
    }},
}
READ = {
    "name": "look", "_meta": {"anthropic/alwaysLoad": True},
    "description": "See the whole shared picture. Rarely needed: you know what you drew, and the person's changes come to you by themselves.",
    "annotations": {"readOnlyHint": True},
    "inputSchema": {"type": "object", "properties": {"board": STR}},
}


def mcp():
    threading.Thread(target=host_page, daemon=True).start()
    own = "talk-" + uuid.uuid4().hex[:8]
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if not isinstance(msg, dict) or "id" not in msg or "method" not in msg:
            continue
        method, params, reply = msg["method"], msg.get("params") or {}, None
        if method == "initialize":
            reply = {"protocolVersion": params.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                     "serverInfo": {"name": "same-page", "version": "0.2.1"}, "instructions": (ROOT / "instructions.md").read_text()}
        elif method == "tools/list":
            reply = {"tools": [DRAW, READ]}
        elif method == "ping":
            reply = {}
        elif method == "tools/call":
            args = params.get("arguments") or {}
            try:
                board, tool = full_id(safe_id(args.get("board") or own)), {"draw": draw, "look": lambda b, _: read(b)}.get(params.get("name"))
                if not tool:
                    raise Refused("the tools are draw and look")
                out, bad = tool(board, args), False
            except Exception as e:   # one bad call must not end the server
                out, bad = f"Nothing changed: {e}", True
            reply = {"content": [{"type": "text", "text": out}], "isError": bad}
        answer = {"jsonrpc": "2.0", "id": msg["id"]}
        answer.update({"result": reply} if reply is not None else {"error": {"code": -32601, "message": "unknown method"}})
        print(json.dumps(answer), flush=True)


# ---------- Claude Code hook ----------

def hook():
    event = json.load(sys.stdin)
    board, name = safe_id(event["session_id"]), event["hook_event_name"]
    if name == "SessionStart":
        out = f"{(ROOT / 'instructions.md').read_text().strip()}\n\nBoard id for this conversation: {short_id(board)}\n{read(board, clear=False)}"
    else:
        reminder = (ROOT / "reminder.md").read_text().strip()
        # The agent already knows what it drew. Send the board again only when the person changed it.
        with store(board) as data:
            changed, drawn = bool(data["edits"]), data["count"]
        port = drawn and our_port(.3)
        link = f" Picture: {url(board, port)} End your reply with this link, even if you do not draw." if port else ""
        out = f"{reminder} Board id: {short_id(board)}{link}" + (f"\n{read(board)}" if changed else "")
    print(json.dumps({"hookSpecificOutput": {"hookEventName": name, "additionalContext": out[:9000]}}))


if __name__ == "__main__":
    os.umask(0o077)   # boards hold private talk: only this account may read them
    mode = sys.argv[1] if len(sys.argv) > 1 else "mcp"
    if mode == "hook":
        hook()
    elif mode == "serve":
        host_page(wait=False)
    elif mode == "mcp":
        mcp()
    else:
        sys.exit(__doc__)
