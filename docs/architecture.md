# Architecture

```mermaid
flowchart LR
    U[User<br/>Streamlit / CLI] --> P[Planner agent<br/>tool-calling loop]
    P -->|system prompt| M[(Long-term memory<br/>SQLite: profile, trips, rules)]
    P --> T{Toolbox}
    T --> S[search_destinations<br/>get_destination<br/>check_season]
    T --> C[estimate_trip_cost]
    T --> R[search_guides]
    T --> W[remember_fact<br/>log_trip / add_rule]
    T --> G[ask_local_guide]
    G --> LG[Local-guide sub-agent<br/>only tool: search_guides]
    S --> DB[(SQLite<br/>30 destinations)]
    C --> DB
    R --> H[Hybrid retrieval<br/>BM25 + Chroma, RRF]
    LG --> H
    H --> V[(Chroma<br/>150 guide chunks)]
    W --> M
    X[Any MCP client<br/>Claude Desktop, Cursor] -->|stdio| MCP[MCP server<br/>tools, resources, prompt]
    MCP --> T
```

## Design decisions

| Decision | Why |
|---|---|
| Plain OpenAI-compatible SDK, no agent framework | The loop is ~40 lines and fully visible; any provider with an OpenAI-style API works (OpenAI, Groq, Ollama, vLLM). |
| Facts come from tools, never from the model | Prices, seasons and arithmetic are deterministic Python, so they are testable and the model cannot invent them. |
| One `Toolbox` behind the agent, the MCP server and the tests | A single implementation of every rule; MCP is a thin adapter. |
| Guides chunked by section with `destination`/`section` metadata | Lets the agent filter ("food in Kochi") and cite sources like `[kochi#food]`. |
| Hybrid retrieval (BM25 + dense, reciprocal-rank fusion) | Beat dense-only on hit@4, MRR and destination accuracy in `evals/retrieval_eval.py`; names like "Vittala" or "dabeli" are exact-match terms embeddings blur. |
| Memory split into profile / trips / rules, written through tools | The model decides what is worth saving, the schema decides what is allowed (unknown keys are rejected). |
| Local guide as a sub-agent with one tool | Keeps "what to do" answers grounded in the corpus and the planner's context short; the boundary is where an agent-to-agent (A2A) protocol would sit if the guide ran as its own service. |
| Short-term memory = last 12 turns of final messages | Bounds context size; tool chatter is dropped after each turn. |

## Request walk-through

"We are 4 friends from Pune with ₹15,000 each. Goa for 4 days in December?"

1. System prompt is built with recalled memory (e.g. `home_city=Pune`).
2. Model calls `check_season(goa, December)` → `best`.
3. Model calls `estimate_trip_cost(goa, days=4, travellers=4, origin=Pune, budget_per_person=15000)` → 2 rooms, stay share, daily spend, return travel, 10% buffer, `within_budget`.
4. Optionally `ask_local_guide(Goa, ...)` → grounded suggestions with sources.
5. Model writes the answer from tool outputs; the UI shows every tool call and its result.
