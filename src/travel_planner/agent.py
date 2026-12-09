"""The planner agent: a tool-calling loop over the Toolbox, plus a guide sub-agent.

Flow for one user turn
    1. system prompt = role + rules + recalled long-term memory
    2. loop up to max_steps: LLM -> tool calls -> tool results -> LLM ...
    3. stop when the LLM answers without tool calls

The planner can delegate "what to do / eat / expect there" questions to a
LocalGuide sub-agent through the `ask_local_guide` tool. The guide only sees the
guides index, so its answers stay grounded in the corpus; the planner owns
costs, seasons and memory. That split mirrors an agent-to-agent setup in one
process; see docs/architecture.md.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from .config import get_settings
from .db import DestinationStore
from .llm import LLM, OpenAIChat
from .memory import Memory
from .rag import GuideIndex
from .tools import Tool, Toolbox, to_json

PLANNER_PROMPT = """You are a travel planner for trips within India. Today is {today}.

How you work
- Use tools for every fact: destinations, seasons and costs come from get_destination, check_season, search_destinations and estimate_trip_cost. Never invent prices or do arithmetic yourself.
- Before recommending a place for a month, call check_season. If the verdict is "avoid", say so and offer the alternatives.
- For cost questions call estimate_trip_cost with the travellers, days, tier, origin and budget you know.
- For things to do, food and tips, call ask_local_guide or search_guides and cite sources like [goa#highlights].
- Only recommend destinations that exist in the database.
- If the number of travellers, days or month is missing and it changes the answer, make a sensible assumption and state it, or ask one short question.
- When the user states a lasting preference (home city, diet, budget, interests, pace), save it with remember_fact. When they settle on a trip, call log_trip. Standing instructions go to add_rule.
- Final answers: short, scannable, INR amounts, the assumptions you made.

{memory}"""

GUIDE_PROMPT = """You are a local guide. Answer only from the passages returned by search_guides; if they do not cover it, say so.
Give 3-6 concrete suggestions and cite each with its source id in brackets, like [hampi#highlights]."""


@dataclass
class Step:
    tool: str
    args: dict
    result: dict
    ms: int


@dataclass
class TurnResult:
    answer: str
    steps: list[Step] = field(default_factory=list)
    llm_calls: int = 0
    usage: dict = field(default_factory=dict)
    stopped: bool = False

    @property
    def tools_used(self) -> list[str]:
        return [s.tool for s in self.steps]


def run_loop(llm: LLM, toolbox_call, tools: list[Tool], messages: list[dict], max_steps: int) -> TurnResult:
    schemas = [t.schema() for t in tools]
    res = TurnResult(answer="")
    for _ in range(max_steps):
        reply = llm.complete(messages, schemas)
        res.llm_calls += 1
        for k, v in reply.usage.items():
            res.usage[k] = res.usage.get(k, 0) + v
        messages.append(reply.as_message())
        if not reply.tool_calls:
            res.answer = reply.content or ""
            return res
        for tc in reply.tool_calls:
            t0 = time.perf_counter()
            out = toolbox_call(tc.name, tc.arguments)
            res.steps.append(Step(tc.name, tc.arguments, out, int((time.perf_counter() - t0) * 1000)))
            messages.append({"role": "tool", "tool_call_id": tc.id, "content": to_json(out)})
    res.stopped = True
    res.answer = "I stopped after too many steps. Try narrowing the question to one destination."
    return res


class LocalGuide:
    """Sub-agent with one tool (search_guides) and its own short context."""

    def __init__(self, llm: LLM, toolbox: Toolbox, max_steps: int = 3):
        self.llm, self.toolbox, self.max_steps = llm, toolbox, max_steps
        self.tool = next(t for t in toolbox.tools() if t.name == "search_guides")

    def ask(self, destination: str, question: str, month: str | None = None) -> dict:
        q = f"Destination: {destination}. " + (f"Month: {month}. " if month else "") + f"Question: {question}"
        msgs = [{"role": "system", "content": GUIDE_PROMPT}, {"role": "user", "content": q}]
        r = run_loop(self.llm, self.toolbox.call, [self.tool], msgs, self.max_steps)
        return {"guide_answer": r.answer, "sources": [p["source"] for s in r.steps for p in s.result.get("passages", [])]}


class TravelAgent:
    def __init__(self, llm: LLM | None = None, user_id: str = "default", store: DestinationStore | None = None,
                 index: GuideIndex | None = None, memory: Memory | None = None, max_steps: int | None = None):
        s = get_settings()
        self.llm = llm or OpenAIChat(s.llm_model, s.llm_base_url)
        self.max_steps = max_steps or s.max_agent_steps
        self.toolbox = Toolbox(store or DestinationStore(), index or GuideIndex(), memory or Memory(user_id))
        self.guide = LocalGuide(self.llm, self.toolbox)
        self.toolbox.extra.append(Tool(
            "ask_local_guide",
            "Ask the local-guide agent what to do, eat and expect at a destination (optionally in a month). Returns a grounded answer with sources.",
            {"type": "object", "properties": {
                "destination": {"type": "string"}, "question": {"type": "string"}, "month": {"type": "string"}},
             "required": ["destination", "question"]},
            self.guide.ask,
        ))
        self.history: list[dict] = []  # short-term memory for this chat

    def system_prompt(self) -> str:
        return PLANNER_PROMPT.format(today=time.strftime("%d %B %Y"), memory=self.toolbox.memory.recall()).strip()

    def chat(self, user_message: str) -> TurnResult:
        self.history.append({"role": "user", "content": user_message})
        # keep the last 12 turns of short-term memory to bound the context
        window = self.history[-24:]
        messages = [{"role": "system", "content": self.system_prompt()}, *window]
        start = len(messages)
        res = run_loop(self.llm, self.toolbox.call, self.toolbox.tools(), messages, self.max_steps)
        self.history.extend(m for m in messages[start:] if m["role"] == "assistant" and not m.get("tool_calls"))
        return res

    def reset(self) -> None:
        self.history.clear()
