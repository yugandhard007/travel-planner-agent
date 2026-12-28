"""MCP server: exposes the planner's data and tools to any MCP client
(Claude Desktop, Cursor, VS Code, or this repo's own client).

    Tools      search_destinations, get_destination, check_season,
               estimate_trip_cost, search_guides
    Resources  travel://destinations, travel://destination/{dest_id}, travel://guide/{dest_id}
    Prompt     plan_trip(destination, days, travellers, month, budget_per_person)

Run:  python -m travel_planner.mcp_server        (stdio transport)
Never print() here: stdout carries the MCP protocol.
"""

from __future__ import annotations

import json

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from .config import get_settings
from .db import DestinationStore
from .memory import Memory
from .rag import GuideIndex
from .tools import Toolbox

server = MCPServer("travel-planner", instructions="Indian destination data, seasons, cost estimates and guides.", log_level="WARNING")

_tb: Toolbox | None = None


def tb() -> Toolbox:
    global _tb
    if _tb is None:
        _tb = Toolbox(DestinationStore(), GuideIndex(), Memory("mcp"))
    return _tb


@server.tool(annotations=ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False,
))
def search_destinations(month: str | None = None, interests: list[str] | None = None, region: str | None = None,
                        tier: str = "mid", max_daily_budget_inr: int | None = None, days: int | None = None,
                        limit: int = 5) -> dict:
    """Find Indian destinations that fit a month, interests, region and per-day budget (INR)."""
    return tb().search_destinations(month, interests, region, tier, max_daily_budget_inr, days, None, limit)


@server.tool(annotations=ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False,
))
def get_destination(name: str) -> dict:
    """Facts for one destination: tags, best/avoid months, daily cost by tier, recommended days."""
    return tb().get_destination(name)


@server.tool(annotations=ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False,
))
def check_season(destination: str, month: str) -> dict:
    """Is this month a good time to visit? best / ok / avoid, with alternatives."""
    return tb().check_season(destination, month)


@server.tool(annotations=ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False,
))
def estimate_trip_cost(destination: str, days: int, travellers: int = 2, tier: str = "mid",
                       origin: str | None = None, budget_per_person: int | None = None) -> dict:
    """Per-person and group cost estimate in INR with a budget check."""
    return tb().estimate_trip_cost(destination, days, travellers, tier, origin, budget_per_person)


@server.tool(annotations=ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False,
))
def search_guides(query: str, destination: str | None = None, k: int = 4) -> dict:
    """Semantic search over destination guides (things to do, food, tips). Returns passages with source ids."""
    return tb().search_guides(query, destination, None, k)


@server.resource("travel://destinations")
def destinations_resource() -> str:
    """All destinations with region, tags and best months."""
    return json.dumps([d.to_dict() for d in tb().store.all()], ensure_ascii=False)


@server.resource("travel://destination/{dest_id}")
def destination_resource(dest_id: str) -> str:
    """One destination's record."""
    return json.dumps(tb().get_destination(dest_id), ensure_ascii=False)


@server.resource("travel://guide/{dest_id}")
def guide_resource(dest_id: str) -> str:
    """The full markdown guide for a destination."""
    path = get_settings().guides_dir / f"{dest_id}.md"
    return path.read_text(encoding="utf-8") if path.exists() else f"No guide for {dest_id}"


@server.prompt()
def plan_trip(destination: str, days: str = "4", travellers: str = "2", month: str = "", budget_per_person: str = "") -> str:
    """A ready-made planning request."""
    parts = [f"Plan a {days}-day trip to {destination} for {travellers} people"]
    if month:
        parts.append(f"in {month}")
    if budget_per_person:
        parts.append(f"with a budget of INR {budget_per_person} per person")
    return " ".join(parts) + ". Check the season, estimate the cost, and suggest a day-by-day plan with sources."


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
