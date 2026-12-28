# Travel Planner Agent

[![M8ven Score](https://m8ven.ai/badge/mcp/yugandhard007-travel-planner-agent-gvs3uw?v=72ee1eb3fb3dcf3804d4f56ea3efac4a)](https://m8ven.ai/mcp/yugandhard007-travel-planner-agent-gvs3uw?s=readme)

A tool-calling AI agent that plans trips within India. It recommends destinations for a month, interests and budget, checks the season, prices the trip for a group from their home city, suggests what to do with cited sources, and remembers each user's preferences across chats. The same tools are served over **MCP**, so Claude Desktop, Cursor or any MCP client can use them.

![Demo: group trip pricing, season warnings, long-term memory and the offline Explore tab, live on Claude Haiku 5.5](docs/demo.gif)

[Watch the full demo video (MP4)](docs/demo.mp4) · Group trip pricing, season warnings, long-term memory and the offline Explore tab, live on Claude Haiku 5.5.

![Explore tab](docs/explore_tab.png)

## Plan a trip without an API key

After setup, choose **India Planner** in the Streamlit sidebar or run

```bash
streamlit run app/pages/1_India_Planner.py
```

Try four friends travelling for three days. Choose adventure or downtime, enter the group budget and departure city, then compare destinations. The shortlist uses seasonal guidance, interests, trip length and a twin-share budget estimate. It excludes destinations marked avoid for any part of the trip.

Compare a dorm bed, lodge room and whole home using the same dates and occupancy. For four people over two nights, ₹900 per bed costs ₹7,200, two ₹1,500 twin rooms cost ₹6,000 and a ₹2,800 home costs ₹5,600. These are illustrative prices. Use final checkout totals including mandatory fees. Confirm capacity, cancellation and transport before choosing.

The planner accepts one quote per accommodation type and includes an allowance for extra activities and a 10% reserve. Live inventory is optional and requires Booking.com partner access. Review examples cover selected properties. Optional review excerpts and personal trip notes trigger keyword-based packing suggestions. The downloaded Markdown brief omits those raw notes. Check opening times, weather and permits separately.

### Optional live data in India Planner

- **Forecast** — Click Check forecast to send destination coordinates to [Open-Meteo](https://open-meteo.com/). Only returned dates within the 16-day window are shown. The maximum rain probability and low temperature can add packing suggestions. Snapshots expire after 60 minutes. The [free service](https://open-meteo.com/en/terms) is for non-commercial use only. Configure `OPEN_METEO_API_KEY` for the commercial customer endpoint before commercial use.
- **Maps** — Open Google Maps searches for stays, food and activities. Selecting a departure city also provides directions. These links do not estimate live travel time in the app.
- **Stays and guest feedback** — Set `BOOKING_API_KEY` and `BOOKING_AFFILIATE_ID` in the server environment using [authorised Demand API credentials](https://developers.booking.com/demand/docs/getting-started/prerequisites). Restart Streamlit. Never commit secrets. Choose an overnight trip, open Live availability, confirm eligibility and request quotes. The 3.2 integration supports India-based desktop searches for adults and sends the dates, occupancy and destination coordinates. It compares up to five INR totals from the first ten results within 10 km, with optional English guest feedback if permitted. Rates and review snapshots expire after ten minutes. Check occupancy and final fees on the property page. No reservations are made. Partner links may earn commission.
- **Personal preferences** — Export a JSON list of recurring packing items and import it on another trip. Personal notes and review excerpts are excluded from that file. Provider requests do not include those notes.

Provider tests use simulated responses. Run `python -m pytest -q` after installing development dependencies. Manual estimates and quotes remain available without network access.

## Web chat privacy

Each Streamlit session has its own in-memory database. **New chat** keeps preferences, trip records and standing rules in that session. **Forget me** clears them and the current conversation. A fresh session starts empty. There is no account login or cross-device history. The web app no longer reads earlier on-disk profiles, which remain on the host. The local CLI still uses persistent profiles. Clearing chat does not delete records retained by external providers.

## What it shows

| Capability | How |
|---|---|
| Structured data | 30 curated destinations in SQLite: region, interests, best/avoid months, daily cost by travel style |
| Retrieval (RAG) | 150 guide sections in ChromaDB, **hybrid BM25 + dense retrieval with reciprocal-rank fusion**, metadata filters, citations like `[hampi#highlights]` |
| Tools | 9 typed tools; all prices, seasons and arithmetic are deterministic Python, never the model |
| Agent | Plain tool-calling loop over any OpenAI-compatible API, step limit, full tool trace |
| Multi-agent | A local-guide sub-agent with a single retrieval tool keeps "what to do" answers grounded |
| Memory | Session-only web memory and persistent local CLI profiles |
| MCP | MCP server with 5 tools, 3 resources and a `plan_trip` prompt (stdio) |
| UI | Streamlit chat with an expandable tool trace, and an offline Explore tab |
| Quality | 29 pytest tests (scripted LLM, no network), retrieval and recommender evals, rule-based agent eval |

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

Run on **Claude Haiku 5.5** (`claude-haiku-5-5`) through an OpenAI-compatible endpoint, which also shows the agent is provider-agnostic. Full trace and answers: [evals/results/agent.json](evals/results/agent.json).

| Scenario | Checks | LLM calls | Time |
|---|---|---|---|
| Manali in July (season warning + alternative) | 3/3 | 2 | 3.8 s |
| 4 friends from Pune, Goa, ₹15,000 each (cost + budget verdict) | 5/5 | 4 | 8.7 s |
| Beach in December at ~₹5,000/day (no invented places) | 3/3 | 8 | 33.0 s |
| Hampi, 2 days (grounded, cited guide answer) | 3/3 | 2 | 10.7 s |
| Gokarna (not in the data: says so) | 2/2 | 3 | 13.2 s |
| Andaman luxury on ₹20,000 (says it does not fit) | 2/2 | 6 | 16.1 s |
| 5-day Kerala plan with costs and things to do | 3/4 | 5 | 29.0 s |
| Jaisalmer in May (heat warning) | 2/2 | 2 | 3.2 s |
| Preferences remembered in a brand-new chat | 4/4 | | |

**27 of 28 checks pass (96%); 8 of 9 scenarios pass fully.** The retrieval and recommender numbers above were reproduced exactly on the same run.

What the run taught me:
- The one failure is efficiency, not correctness: the Kerala plan used 13 tool calls against a budget of 8. Open-ended requests make the model re-price several variants.
- The model saves preferences more eagerly than intended (`remember_fact` in 4 of 8 single-turn scenarios, often storing one-off trip details as lasting preferences). Next step: only save facts the user states about themselves, and add a check for it.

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
- Tighten tool use on open-ended requests (cap re-pricing, cache identical tool calls) and make memory writes stricter, per the agent eval findings.

## License

MIT
