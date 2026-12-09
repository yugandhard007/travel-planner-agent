# Travel Planner Agent

A tool-calling AI agent that plans trips within India. It recommends destinations for a month, interests and budget, checks the season, prices the trip for a group from their home city, suggests what to do with cited sources, and remembers each user's preferences across chats. The same tools are served over **MCP**, so Claude Desktop, Cursor or any MCP client can use them.

![Explore tab](docs/explore_tab.png)

## What it shows

| Capability | How |
|---|---|
| Structured data | 30 curated destinations in SQLite: region, interests, best/avoid months, daily cost by travel style |
| Retrieval (RAG) | 150 guide sections in ChromaDB, **hybrid BM25 + dense retrieval with reciprocal-rank fusion**, metadata filters, citations like `[hampi#highlights]` |
| Tools | 9 typed tools; all prices, seasons and arithmetic are deterministic Python, never the model |
| Agent | Plain tool-calling loop over any OpenAI-compatible API, step limit, full tool trace |
| Multi-agent | A local-guide sub-agent with a single retrieval tool keeps "what to do" answers grounded |
| Memory | Short-term chat window plus long-term SQLite memory: profile facts, trip history, standing rules |
| MCP | MCP server with 5 tools, 3 resources and a `plan_trip` prompt (stdio) |
| UI | Streamlit chat with an expandable tool trace, and an offline Explore tab |
| Quality | 16 pytest tests (scripted LLM, no network), retrieval and recommender evals, rule-based agent eval |

## Architecture

```mermaid
flowchart LR
    U[User: Streamlit / CLI] --> P[Planner agent]
    P --> M[(Memory: profile, trips, rules)]
    P --> T{Toolbox}
    T --> DB[(SQLite: 30 destinations)]
    T --> H[Hybrid retrieval: BM25 + Chroma]
    T --> G[Local-guide sub-agent] --> H
    X[MCP client] -->|stdio| MCP[MCP server] --> T
```

Design decisions and a request walk-through: [docs/architecture.md](docs/architecture.md).

## Results

All numbers are reproducible with the commands below.

**Retrieval** (`evals/retrieval_eval.py`): 40 hand-written questions, each labelled with the guide section that answers it, searched across the whole corpus with no destination filter.

| Mode | hit@1 | hit@4 | MRR@10 | right destination @1 |
|---|---|---|---|---|
| BM25 only | 0.78 | 0.95 | 0.85 | 0.93 |
| Dense only (MiniLM) | 0.80 | 0.93 | 0.85 | 0.90 |
| **Hybrid (RRF, default)** | 0.78 | **0.95** | **0.86** | **0.95** |

Both hybrid misses at k=4 found the right destination but a neighbouring section (e.g. "Overview" instead of "Getting around").

**Recommender** (`evals/recommender_eval.py`):
- 500 random filter combinations, 391 recommendations checked against hard rules (no avoid-month, within budget, interest match, right region): **0 violations**.
- 12 labelled requests (e.g. "snow in December", "monsoon weekend near Pune"): precision@3 **1.0**, hit@3 **1.0**. Small set; it guards against ranking regressions rather than proving quality.

**Agent** (`evals/agent_eval.py`): 9 scenarios with rule-based checks on the tool trace and answer (season warnings, budget verdict matches the cost tool, no invented destinations, citations, memory carried into a new chat).

AGENT_RESULTS_PLACEHOLDER

## Run it

```bash
git clone https://github.com/yugandhard007/travel-planner-agent && cd travel-planner-agent
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env            # add OPENAI_API_KEY (or another OpenAI-compatible endpoint)
export $(grep -v '^#' .env | xargs)

travel-planner build            # SQLite + Chroma index (first run downloads the 80 MB MiniLM ONNX model)
streamlit run app/streamlit_app.py
travel-planner ask "We are 4 friends from Pune with 15000 each. Goa for 4 days in December?"
travel-planner chat --user me   # multi-turn, with memory

pytest -q                       # 16 tests, no API key needed
python evals/retrieval_eval.py
python evals/recommender_eval.py
python evals/agent_eval.py      # needs a key
```

### Use it from Claude Desktop (MCP)

```json
{
  "mcpServers": {
    "travel-planner": {
      "command": "/path/to/travel-planner-agent/.venv/bin/travel-planner-mcp"
    }
  }
}
```

## Project layout

```
src/travel_planner/
  db.py          SQLite store and ranked search
  rag.py         guide chunking, Chroma index, BM25, hybrid fusion
  costs.py       group cost model (rooms, daily spend, return travel, buffer)
  tools.py       the 9 tools + JSON schemas
  memory.py      profile / trips / rules
  llm.py         OpenAI-compatible client + scripted LLM for tests
  agent.py       planner loop and local-guide sub-agent
  mcp_server.py  MCP tools, resources, prompt
  cli.py
app/streamlit_app.py
data/            destinations.csv, guides/*.md
evals/           retrieval, recommender, agent evals + results/
tests/
```

## Limitations and next steps

- Costs and seasons are planning estimates, not live prices; a flights/hotels API tool would replace the distance-band fare model.
- 30 destinations; adding one is a CSV row plus a guide file.
- The guide sub-agent runs in-process. Serving it as its own A2A service is the natural next step if another team owned it.
- Agent checks are rule-based; adding an LLM-as-judge for itinerary quality would complement them.

## License

MIT
