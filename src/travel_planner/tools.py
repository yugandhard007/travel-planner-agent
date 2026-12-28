"""Tools the agent can call. Each is a plain Python function plus a JSON schema.

The same functions back the agent loop (agent.py), the MCP server
(mcp_server.py) and the tests, so there is one implementation of each rule.
"""

from __future__ import annotations

import calendar
import json
from dataclasses import dataclass, field
from typing import Any, Callable

from . import costs
from .db import TIERS, DestinationStore
from .memory import Memory
from .rag import GuideIndex

MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})


def parse_month(m: Any) -> int | None:
    if m in (None, ""):
        return None
    if isinstance(m, int) or (isinstance(m, str) and m.strip().isdigit()):
        v = int(m)
        return v if 1 <= v <= 12 else None
    return MONTHS.get(str(m).strip().lower()[:3]) or MONTHS.get(str(m).strip().lower())


def month_name(i: int) -> str:
    return calendar.month_name[i]


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    fn: Callable[..., Any]

    def schema(self) -> dict:
        return {"type": "function", "function": {"name": self.name, "description": self.description, "parameters": self.parameters}}


@dataclass
class Toolbox:
    store: DestinationStore
    index: GuideIndex
    memory: Memory
    extra: list[Tool] = field(default_factory=list)

    # tool implementations -------------------------------------------------
    def search_destinations(self, month=None, interests=None, region=None, tier="mid",
                            max_daily_budget_inr=None, days=None, exclude=None, limit=5) -> dict:
        mi = parse_month(month)
        if isinstance(interests, str):
            interests = [x.strip() for x in interests.split(",") if x.strip()]
        exclude_ids = []
        for e in exclude or []:
            d = self.store.get(e)
            if d:
                exclude_ids.append(d.id)
        results = self.store.search(
            month=mi, tags=interests, region=region, tier=tier if tier in TIERS else "mid",
            max_daily_budget_inr=int(max_daily_budget_inr) if max_daily_budget_inr else None,
            days=int(days) if days else None, exclude=exclude_ids, limit=int(limit or 5),
        )
        return {
            "filters": {"month": month_name(mi) if mi else None, "interests": interests, "region": region,
                        "tier": tier, "max_daily_budget_inr": max_daily_budget_inr, "days": days},
            "results": [
                {"id": d.id, "name": d.name, "state": d.state, "match_score": d.score,
                 "season": d.season(mi) if mi else "n/a", "tags": d.tags,
                 "daily_cost_inr": d.cost[tier if tier in TIERS else "mid"],
                 "recommended_days": f"{d.min_days}-{d.max_days}"}
                for d in results
            ],
            "note": None if results else "No destination fits all filters. Relax budget, month or interests.",
            "known_interests": self.store.all_tags() if not results else None,
        }

    def get_destination(self, name: str) -> dict:
        d = self.store.get(name)
        if not d:
            return {"error": f"'{name}' is not in the database", "available": [x.name for x in self.store.all()]}
        return d.to_dict()

    def search_guides(self, query: str, destination: str | None = None, section: str | None = None, k: int = 4) -> dict:
        dest_id = None
        if destination:
            d = self.store.get(destination)
            if not d:
                return {"error": f"'{destination}' is not in the database"}
            dest_id = d.id
        chunks = self.index.search(query, k=int(k or 4), destination=dest_id, section=section)
        return {"passages": [{"source": c.cite(), "text": c.text} for c in chunks]}

    def check_season(self, destination: str, month) -> dict:
        d = self.store.get(destination)
        mi = parse_month(month)
        if not d:
            return {"error": f"'{destination}' is not in the database"}
        if not mi:
            return {"error": f"could not read month '{month}'"}
        verdict = d.season(mi)
        out = {"destination": d.name, "month": month_name(mi), "verdict": verdict,
               "best_months": [month_name(m) for m in d.best_months],
               "avoid_months": [month_name(m) for m in d.avoid_months]}
        if verdict == "avoid":
            alts = self.store.search(month=mi, tags=d.tags[:2], exclude=[d.id], limit=3)
            out["alternatives_this_month"] = [a.name for a in alts]
        return out

    def estimate_trip_cost(self, destination: str, days: int, travellers: int = 2, tier: str = "mid",
                           origin: str | None = None, budget_per_person: int | None = None) -> dict:
        d = self.store.get(destination)
        if not d:
            return {"error": f"'{destination}' is not in the database"}
        for field, value in (("days", days), ("travellers", travellers), ("budget_per_person", budget_per_person)):
            if field == "budget_per_person" and value is None:
                continue
            if type(value) is not int or value < 1:
                return {"error": f"{field} must be a positive whole number."}
        if tier not in TIERS:
            return {"error": f"Choose a tier from {list(TIERS)}."}
        est = costs.estimate(d, days=days, travellers=travellers, tier=tier, origin=origin,
                             budget_per_person=int(budget_per_person) if budget_per_person else None).to_dict()
        if origin and origin.strip().lower() not in costs.ORIGINS:
            est["warning"] = f"origin '{origin}' unknown; return travel not included. Known: {sorted(set(costs.ORIGINS))}"
        est["return_travel_included"] = est.get("distance_km") is not None
        est["nights"] = max(days - 1, 1)
        if not origin:
            est["warning"] = "Return travel excluded. Supply a departure city for a fuller estimate."
        if budget_per_person is not None:
            est["group_budget_inr"] = budget_per_person * travellers
            est["group_balance_inr"] = est["group_budget_inr"] - est["total_group"]
            est["budget_scope"] = "including return travel" if est["return_travel_included"] else "excluding return travel"
        est["currency"] = "INR"
        est["note"] = "Planning estimate incl. 10% buffer; check live prices before booking."
        return est

    def remember_fact(self, key: str, value: str) -> dict:
        return self.memory.remember_fact(key, value)

    def log_trip(self, destination: str, month: str = "", days: int = 0, status: str = "planned", notes: str = "") -> dict:
        return self.memory.log_trip(destination, month, days, status, notes)

    def add_rule(self, rule: str) -> dict:
        return self.memory.add_rule(rule)

    # registry ---------------------------------------------------------------
    def tools(self) -> list[Tool]:
        S = lambda props, req=(): {"type": "object", "properties": props, "required": list(req)}  # noqa: E731
        month = {"type": "string", "description": "Month name or number, e.g. 'December' or '12'"}
        dest = {"type": "string", "description": "Destination id or name, e.g. 'goa' or 'Hampi'"}
        base = [
            Tool("search_destinations",
                 "Find destinations in the database that fit the trip. Drops places to avoid in that month and places over the daily budget, then ranks by interest match, season and trip length.",
                 S({"month": month,
                    "interests": {"type": "array", "items": {"type": "string"}, "description": "Interest tags such as beach, mountains, heritage, food, adventure, spiritual, nature"},
                    "region": {"type": "string", "enum": ["North", "South", "East", "West", "Islands"]},
                    "tier": {"type": "string", "enum": list(TIERS)},
                    "max_daily_budget_inr": {"type": "integer", "description": "All-in spend per person per day"},
                    "days": {"type": "integer"},
                    "exclude": {"type": "array", "items": {"type": "string"}},
                    "limit": {"type": "integer"}}),
                 self.search_destinations),
            Tool("get_destination", "Structured facts for one destination: region, tags, best and avoid months, daily costs by tier, recommended days, airport.",
                 S({"name": dest}, ["name"]), self.get_destination),
            Tool("search_guides",
                 "Search the destination guides for things to do, food, getting around, tips and seasonal warnings. Cite the returned `source` ids in the answer.",
                 S({"query": {"type": "string"}, "destination": dest,
                    "section": {"type": "string", "enum": ["Overview", "Highlights", "Food", "Getting around", "Tips"]},
                    "k": {"type": "integer"}}, ["query"]),
                 self.search_guides),
            Tool("check_season", "Is this month a good time to visit? Returns best/ok/avoid with alternatives when it is a bad month.",
                 S({"destination": dest, "month": month}, ["destination", "month"]), self.check_season),
            Tool("estimate_trip_cost",
                 "Exact per-person and group cost estimate in INR: stay share (2 per room), daily spend, return travel from origin city, 10% buffer, and a budget check.",
                 S({"destination": dest, "days": {"type": "integer"}, "travellers": {"type": "integer"},
                    "tier": {"type": "string", "enum": list(TIERS)},
                    "origin": {"type": "string", "description": "Home city, e.g. Pune, Bengaluru, Delhi"},
                    "budget_per_person": {"type": "integer"}}, ["destination", "days"]),
                 self.estimate_trip_cost),
            Tool("remember_fact",
                 "Save a lasting fact about the user so future chats use it. Keys: home_city, budget_tier, daily_budget_inr, diet, group_size, interests, avoid, pace, travel_months, name.",
                 S({"key": {"type": "string"}, "value": {"type": "string"}}, ["key", "value"]), self.remember_fact),
            Tool("log_trip", "Record a trip the user has planned, booked or taken, with their opinion in notes.",
                 S({"destination": {"type": "string"}, "month": {"type": "string"}, "days": {"type": "integer"},
                    "status": {"type": "string", "enum": ["planned", "booked", "done"]}, "notes": {"type": "string"}}, ["destination"]),
                 self.log_trip),
            Tool("add_rule", "Save a standing planning instruction from the user, e.g. 'no early-morning flights'.",
                 S({"rule": {"type": "string"}}, ["rule"]), self.add_rule),
        ]
        return base + self.extra

    def call(self, name: str, args: dict) -> dict:
        for t in self.tools():
            if t.name == name:
                try:
                    return t.fn(**(args or {}))
                except TypeError as e:
                    return {"error": f"bad arguments for {name}: {e}"}
                except Exception as e:  # tools must never crash the loop
                    return {"error": f"{type(e).__name__}: {e}"}
        return {"error": f"unknown tool {name}"}


def to_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)
