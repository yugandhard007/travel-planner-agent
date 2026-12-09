"""Retrieval eval: 40 hand-written questions, each labelled with the guide
section(s) that answer it. Searches the whole corpus (no destination filter),
which is the hardest setting. Reports hit@1, hit@4 and MRR@10 per mode.

    python evals/retrieval_eval.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from travel_planner.rag import GuideIndex

HERE = Path(__file__).parent


def main() -> dict:
    rows = [json.loads(l) for l in (HERE / "retrieval_set.jsonl").read_text().splitlines() if l.strip()]
    idx = GuideIndex()
    report = {}
    misses = {}
    for mode in ("keyword", "dense", "hybrid"):
        h1 = h4 = rr = d1 = 0.0
        misses[mode] = []
        for r in rows:
            got = [c.id for c in idx.search(r["q"], k=10, mode=mode)]
            ranks = [got.index(e) + 1 for e in r["expect"] if e in got]
            best = min(ranks) if ranks else None
            h1 += best == 1
            d1 += bool(got) and got[0].split(':')[0] == r['expect'][0].split(':')[0]
            h4 += best is not None and best <= 4
            rr += 1 / best if best else 0
            if not best or best > 4:
                misses[mode].append({"q": r["q"], "expect": r["expect"], "top3": got[:3]})
        n = len(rows)
        report[mode] = {"n": n, "hit@1": round(h1 / n, 3), "hit@4": round(h4 / n, 3), "mrr@10": round(rr / n, 3), "dest@1": round(d1 / n, 3)}
    print(f"{'mode':<8} {'hit@1':>6} {'hit@4':>6} {'mrr@10':>7} {'dest@1':>7}")
    for m, v in report.items():
        print(f"{m:<8} {v['hit@1']:>6} {v['hit@4']:>6} {v['mrr@10']:>7} {v['dest@1']:>7}")
    out = HERE / "results" / "retrieval.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"metrics": report, "misses": misses}, indent=2))
    if "-v" in sys.argv:
        print(json.dumps(misses["hybrid"], indent=2))
    return report


if __name__ == "__main__":
    main()
