"""Recommender eval for search_destinations, no LLM involved.

1. Constraint check: 500 random filter combinations. Every returned place must
   (a) not be an 'avoid' month, (b) be within the daily budget for the tier,
   (c) match at least one requested interest, (d) be in the requested region.
2. Labelled cases: hand-written requests with the places a sensible planner
   would put in the top 3. Reports precision@3 (share of the top 3 that are in
   the acceptable set) and hit@3 (at least one acceptable place in the top 3).

    python evals/recommender_eval.py
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from travel_planner.db import TIERS, DestinationStore

HERE = Path(__file__).parent

LABELLED = [
    {"ask": "beach in December, mid budget", "f": {"month": 12, "tags": ["beach"]}, "ok": ["goa", "andaman", "varkala", "pondicherry", "puri"]},
    {"ask": "mountains in May", "f": {"month": 5, "tags": ["mountains"]}, "ok": ["manali", "shimla", "darjeeling", "gangtok", "ooty", "leh", "rishikesh"]},
    {"ask": "heritage in January, budget tier under 2000/day", "f": {"month": 1, "tags": ["heritage"], "tier": "budget", "max_daily_budget_inr": 2000}, "ok": ["hampi", "varanasi", "agra", "jaipur", "jaisalmer", "puri", "mysuru", "madurai", "kochi", "amritsar"]},
    {"ask": "adventure in July", "f": {"month": 7, "tags": ["adventure"]}, "ok": ["leh"]},
    {"ask": "spiritual trip in February", "f": {"month": 2, "tags": ["spiritual"]}, "ok": ["varanasi", "amritsar", "rishikesh", "puri"]},
    {"ask": "South India nature in October, 3 days", "f": {"month": 10, "tags": ["nature"], "region": "South", "days": 3}, "ok": ["munnar", "coorg", "alleppey", "ooty"]},
    {"ask": "monsoon weekend near Pune/Mumbai", "f": {"month": 8, "tags": ["monsoon"]}, "ok": ["lonavala"]},
    {"ask": "food city in November", "f": {"month": 11, "tags": ["food"]}, "ok": ["kolkata", "mumbai", "kochi", "goa", "jaipur", "amritsar", "varanasi", "madurai", "pondicherry"]},
    {"ask": "snow in December", "f": {"month": 12, "tags": ["snow"]}, "ok": ["manali", "shimla", "gangtok"]},
    {"ask": "desert in December", "f": {"month": 12, "tags": ["desert"]}, "ok": ["jaisalmer", "rann-of-kutch"]},
    {"ask": "East India mountains in April", "f": {"month": 4, "tags": ["mountains"], "region": "East"}, "ok": ["darjeeling", "gangtok"]},
    {"ask": "islands diving in March", "f": {"month": 3, "tags": ["diving", "snorkeling"]}, "ok": ["andaman"]},
]


def constraint_check(store: DestinationStore, n: int = 500, seed: int = 7) -> dict:
    rng = random.Random(seed)
    tags = store.all_tags()
    regions = [None, "North", "South", "East", "West", "Islands"]
    violations, results, empty = [], 0, 0
    for _ in range(n):
        f = {
            "month": rng.randint(1, 12),
            "tags": rng.sample(tags, rng.randint(1, 3)),
            "region": rng.choice(regions),
            "tier": rng.choice(TIERS),
            "max_daily_budget_inr": rng.choice([None, 2000, 4000, 6000, 10000]),
            "days": rng.randint(1, 8),
        }
        out = store.search(**f, limit=5)
        empty += not out
        for d in out:
            results += 1
            bad = []
            if f["month"] in d.avoid_months:
                bad.append("avoid-month")
            if f["max_daily_budget_inr"] and d.cost[f["tier"]] > f["max_daily_budget_inr"]:
                bad.append("over-budget")
            if not set(f["tags"]) & set(d.tags):
                bad.append("no-interest-match")
            if f["region"] and d.region != f["region"]:
                bad.append("wrong-region")
            if bad:
                violations.append({"filters": f, "dest": d.id, "why": bad})
    return {"queries": n, "results_checked": results, "empty_result_queries": empty,
            "violations": len(violations), "violation_examples": violations[:5]}


def labelled(store: DestinationStore) -> dict:
    p3 = h3 = 0.0
    rows = []
    for case in LABELLED:
        f = {"tier": "mid", **case["f"]}
        top = [d.id for d in store.search(**f, limit=3)]
        good = [t for t in top if t in case["ok"]]
        p = len(good) / max(len(top), 1)
        p3 += p
        h3 += bool(good)
        rows.append({"ask": case["ask"], "top3": top, "precision@3": round(p, 2)})
    n = len(LABELLED)
    return {"cases": n, "precision@3": round(p3 / n, 3), "hit@3": round(h3 / n, 3), "rows": rows}


def main() -> dict:
    store = DestinationStore()
    rep = {"constraints": constraint_check(store), "labelled": labelled(store)}
    c, l = rep["constraints"], rep["labelled"]
    print(f"constraint check: {c['results_checked']} results from {c['queries']} random queries, {c['violations']} violations")
    print(f"labelled cases:   precision@3 {l['precision@3']}, hit@3 {l['hit@3']} over {l['cases']} cases")
    for r in l["rows"]:
        print(f"  {r['precision@3']:.2f}  {r['ask']:<45} {r['top3']}")
    out = HERE / "results" / "recommender.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(rep, indent=2))
    return rep


if __name__ == "__main__":
    main()
