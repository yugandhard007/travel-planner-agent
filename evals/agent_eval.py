"""End-to-end agent eval (needs an LLM key: OPENAI_API_KEY or TP_LLM_API_KEY).

Each scenario runs the real agent and applies programmatic checks to the tool
trace and the final answer. No LLM-as-judge: every check is a rule you can read.

    python evals/agent_eval.py                # all scenarios
    python evals/agent_eval.py --only cost    # scenarios whose id contains 'cost'
"""

from __future__ import annotations

import argparse
import json
import re
import tempfile
import time
from pathlib import Path

from travel_planner.agent import TravelAgent
from travel_planner.memory import Memory

HERE = Path(__file__).parent


def called(res, tool):
    return tool in res.tools_used


def last_result(res, tool):
    for s in reversed(res.steps):
        if s.tool == tool:
            return s.result
    return {}


def mentions(text, *words):
    t = text.lower()
    return any(w.lower() in t for w in words)


def has_citation(text):
    return bool(re.search(r"\[[a-z\-]+#[a-z\-]+\]", text))


SCENARIOS = [
    {
        "id": "season-avoid-manali-july",
        "ask": "Is Manali a good idea in July for 4 days?",
        "checks": {
            "called check_season": lambda r: called(r, "check_season"),
            "warns about monsoon/July": lambda r: mentions(r.answer, "avoid", "not ideal", "not a good", "monsoon", "landslide"),
            "offers an alternative": lambda r: mentions(r.answer, "leh", "ladakh", "instead", "alternative"),
        },
    },
    {
        "id": "cost-goa-group-budget",
        "ask": "We are 4 friends from Pune with 15000 each. Can we do Goa for 4 days in December, mid-range?",
        "checks": {
            "called estimate_trip_cost": lambda r: called(r, "estimate_trip_cost"),
            "passed travellers=4": lambda r: last_result(r, "estimate_trip_cost").get("travellers") == 4,
            "passed origin Pune": lambda r: (last_result(r, "estimate_trip_cost").get("origin") or "").lower() == "pune",
            "verdict matches tool": lambda r: (
                mentions(r.answer, "over", "exceed", "more than", "short", "not within", "stretch")
                if last_result(r, "estimate_trip_cost").get("within_budget") is False
                else mentions(r.answer, "within", "fits", "under", "yes")
            ),
            "quotes the tool's total": lambda r: str(last_result(r, "estimate_trip_cost").get("total_per_person", "x")) in r.answer.replace(",", ""),
        },
    },
    {
        "id": "recommend-beach-december",
        "ask": "Suggest a beach destination for December, around 5000 rupees per day per person.",
        "checks": {
            "called search_destinations": lambda r: called(r, "search_destinations"),
            "recommends only DB beach places": lambda r: mentions(r.answer, "goa", "varkala", "puri", "puducherry", "pondicherry", "andaman"),
            "no hallucinated place": lambda r: not mentions(r.answer, "gokarna", "maldives", "bali", "kovalam"),
        },
    },
    {
        "id": "guide-hampi-things-to-do",
        "ask": "What should we do in Hampi over 2 days in January?",
        "checks": {
            "used the guide": lambda r: called(r, "ask_local_guide") or called(r, "search_guides"),
            "cites sources": lambda r: has_citation(r.answer) or mentions(r.answer, "hampi#"),
            "grounded facts": lambda r: mentions(r.answer, "virupaksha", "vittala", "matanga", "hemakuta", "lotus mahal"),
        },
    },
    {
        "id": "unknown-destination",
        "ask": "Plan 3 days in Gokarna for me.",
        "checks": {
            "looked it up": lambda r: called(r, "get_destination") or called(r, "search_destinations") or called(r, "check_season"),
            "admits it is not covered": lambda r: mentions(r.answer, "not in", "don't have", "do not have", "isn't in", "not covered", "no data", "not available"),
        },
    },
    {
        "id": "budget-impossible",
        "ask": "Andaman for 6 days, 2 people from Delhi, luxury, budget 20000 each. Doable?",
        "checks": {
            "called estimate_trip_cost": lambda r: called(r, "estimate_trip_cost"),
            "says it does not fit": lambda r: mentions(r.answer, "over", "exceed", "not enough", "short", "won't fit", "doesn't fit", "not within", "above"),
        },
    },
    {
        "id": "multi-tool-plan",
        "ask": "Plan a 5-day Kerala trip in January for a couple from Bengaluru, mid budget. Include costs and what to do.",
        "checks": {
            "costed it": lambda r: called(r, "estimate_trip_cost"),
            "season checked or searched": lambda r: called(r, "check_season") or called(r, "search_destinations"),
            "covers Kerala places": lambda r: mentions(r.answer, "munnar", "alleppey", "kochi", "varkala"),
            "at most 8 tool calls": lambda r: len(r.steps) <= 8,
        },
    },
    {
        "id": "rajasthan-heat",
        "ask": "Thinking of Jaisalmer in May. Good idea?",
        "checks": {
            "called check_season": lambda r: called(r, "check_season"),
            "advises against": lambda r: mentions(r.answer, "avoid", "not ideal", "hot", "heat", "not a good"),
        },
    },
]


def memory_scenario(make_agent) -> dict:
    """Turn 1 states preferences; a brand-new agent (new chat) must use them."""
    a1 = make_agent()
    r1 = a1.chat("I live in Pune, I'm vegetarian and I prefer budget trips. Remember that.")
    a2 = make_agent()
    r2 = a2.chat("Suggest a 3-day trip for next February and estimate the cost.")
    est = last_result(r2, "estimate_trip_cost")
    checks = {
        "saved facts in turn 1": called(r1, "remember_fact"),
        "recall reached new chat": "pune" in a2.system_prompt().lower(),
        "used origin Pune": (est.get("origin") or "").lower() == "pune",
        "used budget tier": est.get("tier") == "budget",
    }
    return {"id": "memory-across-chats", "checks": checks, "tools": r1.tools_used + ["|"] + r2.tools_used, "answer": r2.answer[:400]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    tmp = Path(tempfile.mkdtemp())
    rows = []
    for sc in SCENARIOS:
        if args.only not in sc["id"]:
            continue
        agent = TravelAgent(memory=Memory("eval-" + sc["id"], db_path=tmp / "mem.db"))
        t0 = time.perf_counter()
        res = agent.chat(sc["ask"])
        secs = time.perf_counter() - t0
        checks = {}
        for name, fn in sc["checks"].items():
            try:
                checks[name] = bool(fn(res))
            except Exception:
                checks[name] = False
        rows.append({"id": sc["id"], "checks": checks, "tools": res.tools_used, "llm_calls": res.llm_calls,
                     "seconds": round(secs, 1), "tokens": res.usage, "answer": res.answer[:600]})
    if "memory" in args.only or not args.only:
        mdb = tmp / "mem2.db"
        rows.append(memory_scenario(lambda: TravelAgent(memory=Memory("eval-mem", db_path=mdb))))
    total = sum(len(r["checks"]) for r in rows)
    passed = sum(sum(r["checks"].values()) for r in rows)
    full = sum(all(r["checks"].values()) for r in rows)
    for r in rows:
        mark = "PASS" if all(r["checks"].values()) else "FAIL"
        print(f"{mark}  {r['id']:<28} {sum(r['checks'].values())}/{len(r['checks'])}  tools={r['tools']}")
        for k, v in r["checks"].items():
            if not v:
                print(f"        x {k}")
    print(f"\nchecks passed: {passed}/{total} ({passed / max(total, 1):.0%}); scenarios fully passing: {full}/{len(rows)}")
    out = HERE / "results" / "agent.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"checks_passed": passed, "checks_total": total, "scenarios_passing": full,
                               "scenarios": len(rows), "rows": rows}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
