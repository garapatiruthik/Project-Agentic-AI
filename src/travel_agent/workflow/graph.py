from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph

from travel_agent.agents.advisory_node import advisory_node
from travel_agent.agents.budget_auditor import budget_auditor
from travel_agent.agents.discovery_node import discovery_node
from travel_agent.agents.experience_node import experience_node
from travel_agent.agents.hitl_resolver import hitl_resolver
from travel_agent.agents.intake_node import intake_node
from travel_agent.agents.stay_node import stay_node
from travel_agent.agents.transport_node import transport_node
from travel_agent.config.settings import Settings, get_settings
from travel_agent.state.schema import TravelState
from travel_agent.tools.mcp_manager import MCPManager

MAX_BUDGET_RETRIES = 2
_ALLOWED_STATE_MODELS = [
    ("travel_agent.state.schema", "UserPreferences"),
    ("travel_agent.state.schema", "TransportOption"),
    ("travel_agent.state.schema", "StayOption"),
    ("travel_agent.state.schema", "Activity"),
    ("travel_agent.state.schema", "DayPlan"),
    ("travel_agent.state.schema", "Itinerary"),
    ("travel_agent.state.schema", "Advisory"),
    ("travel_agent.state.schema", "Conflict"),
    ("travel_agent.state.schema", "BudgetReport"),
]


def _state_serializer() -> JsonPlusSerializer:
    return JsonPlusSerializer(allowed_msgpack_modules=_ALLOWED_STATE_MODELS)


def create_workflow(
    manager: MCPManager | None = None,
    checkpointer: Any | None = None,
    settings: Settings | None = None,
) -> Any:
    configured = settings or get_settings()
    tools = manager or MCPManager(configured)
    builder = StateGraph(TravelState)  # ty: ignore[invalid-argument-type]

    async def discover(state: TravelState) -> dict[str, Any]:
        return await discovery_node(state, tools)

    async def search_transport_options(state: TravelState) -> dict[str, Any]:
        return await transport_node(state, tools)

    async def search_stays(state: TravelState) -> dict[str, Any]:
        return await stay_node(state, tools)

    async def plan_experiences(state: TravelState) -> dict[str, Any]:
        return await experience_node(state, tools, configured)

    async def prepare_advisories(state: TravelState) -> dict[str, Any]:
        return await advisory_node(state, tools)

    builder.add_node("intake", intake_node)
    builder.add_node("discovery", discover)
    builder.add_node("transport", search_transport_options)
    builder.add_node("stays", search_stays)
    builder.add_node("experience", plan_experiences)
    builder.add_node("advisory", prepare_advisories)
    builder.add_node("budget", budget_auditor)
    builder.add_node("hitl", hitl_resolver)

    builder.add_edge(START, "intake")
    builder.add_conditional_edges(
        "intake",
        lambda state: "discovery" if not state["preferences"].destination else "transport",
        {"discovery": "discovery", "transport": "transport"},
    )
    builder.add_edge("discovery", "transport")
    builder.add_edge("transport", "stays")
    builder.add_edge("stays", "experience")
    builder.add_edge("experience", "advisory")
    builder.add_edge("advisory", "budget")
    builder.add_conditional_edges(
        "budget",
        _route_after_budget,
        {"hitl": "hitl", "end": END},
    )
    builder.add_conditional_edges(
        "hitl",
        _route_after_hitl,
        {"budget": "budget", "end": END},
    )
    saver = checkpointer if checkpointer is not None else MemorySaver(serde=_state_serializer())
    return builder.compile(checkpointer=saver)


def _route_after_budget(state: TravelState) -> str:
    report = state.get("budget_report")
    has_blocking_conflict = any(
        conflict.severity == "blocking" for conflict in state.get("conflicts", [])
    )
    if (report and report.over_budget) or has_blocking_conflict:
        if state.get("retry_count", 0) < MAX_BUDGET_RETRIES:
            return "hitl"
    return "end"


def _route_after_hitl(state: TravelState) -> str:
    resolution = state.get("human_resolution", {})
    if resolution.get("action") == "recheck" and state.get("retry_count", 0) <= MAX_BUDGET_RETRIES:
        return "budget"
    return "end"


@asynccontextmanager
async def sqlite_checkpointer(path: str | Path) -> AsyncGenerator[AsyncSqliteSaver, None]:
    """Open an async SQLite checkpoint store for the async travel graph."""
    database_path = Path(path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    async with AsyncSqliteSaver.from_conn_string(str(database_path)) as saver:
        saver.serde = _state_serializer()
        await saver.setup()
        yield saver
