import asyncio

from travel_planner.mcp_server import server


def test_local_lookup_annotations():
    tools = asyncio.run(server.list_tools())
    assert {tool.name for tool in tools} == {
        "search_destinations", "get_destination", "check_season",
        "estimate_trip_cost", "search_guides",
    }
    for tool in tools:
        hints = tool.annotations
        assert hints is not None, tool.name
        flags = hints.model_dump(by_alias=True, exclude_unset=True)
        assert flags["readOnlyHint"] is True
        assert flags["destructiveHint"] is False
        assert flags["idempotentHint"] is True
        assert flags["openWorldHint"] is False


def test_cost_validation(toolbox):
    for args in ({"days": 0}, {"travellers": -1}, {"tier": "typo"}, {"budget_per_person": 0}):
        assert "error" in toolbox.estimate_trip_cost("goa", **({"days": 3} | args))


def test_group_budget_scope(toolbox):
    for city in (None, "unknown", "Delhi"):
        result = toolbox.estimate_trip_cost("goa", 3, 3, origin=city, budget_per_person=10000)
        assert result["return_travel_included"] == (city == "Delhi")
        assert result["nights"] == 2
        assert result["group_balance_inr"] == 30000 - result["total_group"]
        if city != "Delhi":
            assert result["warning"] and result["budget_scope"] == "excluding return travel"
