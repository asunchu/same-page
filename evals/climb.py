#!/usr/bin/env python3
"""Hill climbing: score copies of the plugin on the practice talks, and keep one only if it is really better.

  python3 evals/climb.py CURRENT CANDIDATE [CANDIDATE ...]     each is a folder that holds a copy of the plugin

A candidate wins if its score rises by more than the noise and it costs at most 5% more,
or if its score holds and it costs at least 8% less.
It never wins if its replies lose the link to the picture.

  python3 evals/climb.py --final FIRST LAST     the held-back talks, once, after the climb. Never tune on these.
  options: --model NAME, such as codex:gpt-6.3-astra:medium   --jobs N
"""
import argparse, json, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import run

NOISE = 0.01   # two runs of the same plugin differed by about 0.005

def row(name, good, failed):
    turns = [t for r in good for t in r["turns"]]
    return {"name": name, **{k: sum(r["score"][k] for r in good) / len(good) for k in run.SCORES}, "cost": sum(r["cost"] for r in good) / len(good),
            "words": sum(run.spoken(t["reply"]) for t in turns) / len(turns), "failed": failed, "results": good}

def compare(folders, model="sonnet", jobs=16, suites=("practice", "practice_hard")):
    """All folders share one queue, taking turns, so each meets the same network and computer load."""
    cases = [c for s in suites for c in json.loads((run.HERE / "cases" / f"{s}.json").read_text())]
    work = [(c, Path(f).resolve(), model) for c in cases for f in folders]
    with ThreadPoolExecutor(jobs) as pool:
        done = list(pool.map(run.one, work))
    out = []
    for f in folders:
        mine = [d for w, d in zip(work, done) if w[1] == Path(f).resolve()]
        good = [d for d in mine if "score" in d]
        out.append(row(Path(f).name, good, len(mine) - len(good)))
    return out

def better(new, old):
    if new["link"] < old["link"] - .02:   # one reply in about 70 may slip
        return False
    return (new["total"] > old["total"] + NOISE and new["cost"] <= old["cost"] * 1.05) or (new["cost"] and new["total"] >= old["total"] - NOISE / 2 and new["cost"] <= old["cost"] * .92)

if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("folders", nargs="+"); a.add_argument("--final", action="store_true"); a.add_argument("--model", default="sonnet"); a.add_argument("--jobs", type=int, default=16)
    o = a.parse_args(); final = o.final
    rows = compare(o.folders, o.model, o.jobs, suites=("held_back", "held_back_hard") if final else ("practice", "practice_hard"))
    cols = [*run.SCORES, "cost", "words", "failed"]
    print(f"{'':14}" + "".join(f"{c:>11}" for c in cols))
    for r in rows:
        print(f"{r['name']:14}" + "".join(f"{r[c]:11.3f}" for c in cols) + ("   better" if r is not rows[0] and better(r, rows[0]) else ""))
    (run.HERE / "runs").mkdir(exist_ok=True)
    (run.HERE / "runs" / f"{time.strftime('%m%d-%H%M%S')}-{'final' if final else 'climb'}.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
