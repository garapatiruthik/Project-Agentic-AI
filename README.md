# Multi-Agent Travel Planner

A Python 3.11+ travel-planning application built with LangGraph, Pydantic v2, MCP, and Streamlit. It produces a structured itinerary, transparent cost estimate, and travel advisories, and pauses for user input when required details or decisions are missing.

## Architecture

```mermaid
flowchart TD
    UI[Streamlit planner] --> IN[Intake and clarification]
    IN -->|destination missing| DISC[Destination discovery and choice]
    IN -->|destination provided| TRANS[Transport search]
    DISC --> TRANS
    TRANS --> STAY[Stay search and review synthesis]
    STAY --> EXP[Experience and itinerary planning]
    EXP --> ADV[Travel advisories]
    ADV --> AUDIT[Deterministic budget auditor]
    AUDIT -->|within budget| DONE[Itinerary and budget tabs]
    AUDIT -->|over budget or availability conflict| HITL[Human review interrupt]
    HITL -->|recheck selected options| AUDIT
    HITL -->|accept or stop| DONE
    TRANS -.-> MCP[MCP providers]
    STAY -.-> MCP
    EXP -.-> MCP
    ADV -.-> MCP
    MCP -.-> WEB[Tavily web-search fallback]
    MCP -.-> EST[Clearly labeled offline estimates]
```

The graph uses LangGraph checkpointing (`MemorySaver` by default, optional SQLite), typed `TravelState`, and Pydantic v2 domain models. Budget totals are calculated in Python; no model is asked to do arithmetic. When a Groq key is configured, the model writes only a short itinerary note, not prices, availability, or factual advisories.

## Quick start

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
Copy-Item .env.example .env
streamlit run app\streamlit_app.py
```

The first run works without API keys. It uses explicit planning estimates, marks availability and opening hours unverified, and includes reminders to confirm information before booking. Estimates are broad heuristics denominated in the selected currency; they are not current quotes or currency conversions.

## Configure live integrations

Add secrets to the local `.env` file; do not commit it.

- `GROQ_API_KEY` and optionally `GROQ_MODEL`: enables the concise, constrained itinerary note.
- `TAVILY_API_KEY`: enables web-search fallback references when a tool server is not configured or fails.
- `MCP_SERVERS`: JSON object mapping server roles to stdio server launch settings.
- `MCP_TIMEOUT_SECONDS`, `MCP_RETRIES`, `MCP_CIRCUIT_FAILURES`, and `MCP_CIRCUIT_RESET_SECONDS`: MCP resilience controls.
- `SQLITE_PATH`: optional path such as `.data/travel.sqlite3` for persistent graph checkpoints; the default is in-memory.

Example MCP configuration (replace the command and arguments with your installed provider):

```dotenv
MCP_SERVERS={"transport":{"command":"node","args":["C:\\tools\\transport-mcp\\server.js"]},"stays":{"command":"node","args":["C:\\tools\\stays-mcp\\server.js"]}}
```

The role-to-tool contract is:

| MCP role | Tool name | Purpose |
| --- | --- | --- |
| `discovery` | `suggest_destinations` | Destination suggestions |
| `transport` | `search_transport` | Flight, train, and bus options |
| `stays` | `search_stays` | Stay listings, availability, and review snippets |
| `places` | `search_places` | Places, opening hours, and ticket availability |
| `maps` | `get_route` | Google Maps-compatible routes and distances |
| `advisory` | `get_travel_advisories` | Local culture, weather, safety, and related advisories |

Each MCP server is launched as a stdio subprocess for a call. Calls have timeouts, bounded exponential retries, a per-server circuit breaker, structured logs, and an explicit fallback. Tavily search results are references, not parsed price quotes. When no usable priced result is available, the planner returns clearly marked offline estimates rather than presenting them as live listings.

## Human review and checkpointing

The intake node interrupts for missing origin, dates, or budget. If no destination was specified, discovery presents suggestions and waits for a selection. The review card handles reported sold-out options and budget overruns; users can choose alternate options and recalculate, accept the estimate, or stop. The graph limits budget rechecks to two.

`create_workflow()` uses `MemorySaver` by default. For a durable store, use `async with sqlite_checkpointer(path)` and pass the yielded async SQLite saver to `create_workflow(checkpointer=...)`. The Streamlit app applies this automatically when `SQLITE_PATH` is set.

## Tests and evaluations

```powershell
python -m pytest
python -m evals.run_evals
ruff check src tests evals app
ruff format --check src tests evals app
ty check src/travel_agent app/streamlit_app.py tests evals
```

The golden evaluation set covers an India temple trip, flexible Europe city break, work-and-leisure trip, family nature holiday, and a coastal food/shopping weekend. Its rubric checks budget adherence, closed-day avoidance, the 20–30% daily time buffer, and mandatory advisory coverage.

## Project layout

```text
src/travel_agent/   Configuration, typed state, MCP tools, agents, and LangGraph workflow
app/                Streamlit interface
tests/              Budget, MCP resilience, and graph routing/HITL tests
evals/              Golden travel scenarios and rubric runner
```
