#!/usr/bin/env python3
"""What does Same Page add to a conversation? Holds the same talks with and without it.

  python3 evals/cost.py [practice_hard] [--model NAME] [--plugin DIR]
"""
import argparse, json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import run

KEYS = {"new input": "inputTokens", "stored input": "cacheCreationInputTokens", "reused input": "cacheReadInputTokens", "output": "outputTokens"}


def total(runs):
    turns = sum(len(r["turns"]) for r in runs)
    out = {name: sum(m.get(k, 0) for r in runs for m in r["used"].values()) / len(runs) for name, k in KEYS.items()}
    return {**out, "list price, USD": sum(r["cost"] for r in runs) / len(runs), "per message, USD": sum(r["cost"] for r in runs) / turns,
            "seconds per message": sum(t["total_seconds"] for r in runs for t in r["turns"]) / turns, "words per reply": sum(run.spoken(t["reply"]) for r in runs for t in r["turns"]) / turns,
            "messages": turns / len(runs)}


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("suite", nargs="?", default="practice_hard"); a.add_argument("--model", default="sonnet"); a.add_argument("--plugin", default=run.HERE.parent / "plugin")
    o = a.parse_args()
    cases = json.loads((run.HERE / "cases" / f"{o.suite}.json").read_text())
    with ThreadPoolExecutor(6) as pool:
        jobs = {True: [pool.submit(run.talk, c, Path(o.plugin).resolve(), o.model, True) for c in cases],
                False: [pool.submit(run.one, (c, Path(o.plugin).resolve(), o.model)) for c in cases]}
        scored = [j.result() for j in jobs[False]]
        good = [r for r in scored if "score" in r]
        without, with_ = total([j.result() for j in jobs[True]]), total(good)
    print(f"average conversation, {o.suite}, {o.model}\n{'':24}{'without':>12}{'with':>12}{'change':>10}")
    for k in without:
        if "USD" in k and not with_[k]:   # Codex reports tokens, not prices
            continue
        x, y = without[k], with_[k]
        f = "{:12.3f}" if "USD" in k else "{:12,.0f}" if x + y > 200 else "{:12.1f}"
        print(f"{k:24}{f.format(x)}{f.format(y)}{(y / x - 1) * 100 if x else 0:+9.0f}%")
    draws = sorted(t["draw_seconds"] for r in good for t in r["turns"] if t["draw_seconds"])
    print(f"picture score {sum(r['score']['total'] for r in good) / len(good):.3f}   first drawing {draws[len(draws) // 2]} s (median)   failed runs {len(scored) - len(good)}")
