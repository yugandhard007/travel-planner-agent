import asyncio
import os
import sys

from travel_planner.agent import TravelAgent
from travel_planner.llm import Reply, ScriptedLLM, ToolCall


def test_agent_runs_tools_then_answers(store, index, memory):
    llm = ScriptedLLM([
        Reply(None, [ToolCall("c1", "check_season", {"destination": "goa", "month": "December"}),
                     ToolCall("c2", "estimate_trip_cost", {"destination": "goa", "days": 4, "travellers": 2})]),
        Reply("Goa is great in December."),
    ])
    agent = TravelAgent(llm=llm, store=store, index=index, memory=memory)
    res = agent.chat("Goa in December?")
    assert res.tools_used == ["check_season", "estimate_trip_cost"]
    assert res.answer == "Goa is great in December."
    # the second LLM call saw both tool results
    assert sum(1 for m in llm.seen[1] if m["role"] == "tool") == 2


def test_agent_stops_after_max_steps(store, index, memory):
    loop = [Reply(None, [ToolCall(f"c{i}", "get_destination", {"name": "goa"})]) for i in range(10)]
    agent = TravelAgent(llm=ScriptedLLM(loop), store=store, index=index, memory=memory, max_steps=3)
    res = agent.chat("loop")
    assert res.stopped and len(res.steps) == 3


def test_memory_reaches_next_chat(store, index, memory):
    llm = ScriptedLLM([
        Reply(None, [ToolCall("c1", "remember_fact", {"key": "home_city", "value": "Pune"})]),
        Reply("Saved."),
    ])
    TravelAgent(llm=llm, store=store, index=index, memory=memory).chat("I live in Pune")
    fresh = TravelAgent(llm=ScriptedLLM([Reply("hi")]), store=store, index=index, memory=memory)
    assert "home_city=Pune" in fresh.system_prompt()


def test_guide_subagent_is_grounded(store, index, memory):
    llm = ScriptedLLM([
        # planner delegates
        Reply(None, [ToolCall("p1", "ask_local_guide", {"destination": "Hampi", "question": "what to do"})]),
        # guide searches, then answers
        Reply(None, [ToolCall("g1", "search_guides", {"query": "things to do", "destination": "hampi"})]),
        Reply("Visit Vittala Temple [hampi#highlights]."),
        # planner final
        Reply("Day 1: Vittala Temple [hampi#highlights]."),
    ])
    agent = TravelAgent(llm=llm, store=store, index=index, memory=memory)
    res = agent.chat("What to do in Hampi?")
    guide = res.steps[0].result
    assert "hampi#highlights" in guide["sources"]
    # the guide only had search_guides available
    assert res.answer.startswith("Day 1")


def test_mcp_server_lists_tools_and_answers():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-m", "travel_planner.mcp_server"], env=dict(os.environ))
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                names = {t.name for t in (await s.list_tools()).tools}
                out = await s.call_tool("check_season", {"destination": "goa", "month": "July"})
                return names, out.content[0].text

    names, text = asyncio.run(run())
    assert {"search_destinations", "estimate_trip_cost", "check_season", "search_guides"} <= names
    assert '"avoid"' in text
