import asyncio
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from langgraph.types import Command

from travel_agent.config.settings import MCPServerConfig, Settings
from travel_agent.state.schema import UserPreferences
from travel_agent.tools.mcp_manager import MCPManager
from travel_agent.workflow.graph import create_workflow, sqlite_checkpointer


def _preferences(*, destination: str | None = "Jaipur", budget: float = 60_000) -> UserPreferences:
    return UserPreferences(
        origin="Delhi",
        destination=destination,
        start_date=date(2027, 1, 1),
        end_date=date(2027, 1, 3),
        budget=budget,
        currency="INR",
        interests=["temples", "food"],
    )


def _interrupt(state: dict[str, Any]) -> dict[str, Any]:
    return state["__interrupt__"][0].value


def test_graph_routes_through_agents_and_completes_a_within_budget_trip() -> None:
    graph = create_workflow()

    state = asyncio.run(
        graph.ainvoke(
            {"preferences": _preferences(), "conflicts": [], "retry_count": 0},
            {"configurable": {"thread_id": "complete-trip"}},
        )
    )

    assert state["itinerary"].destination == "Jaipur"
    assert state["budget_report"].over_budget is False
    assert state["budget_approved"] is True
    assert {advisory.kind for advisory in state["advisories"]} == {
        "culture",
        "weather",
        "tickets",
        "local_norms",
        "safety",
    }
    assert len(state["transport_options"]) == 3
    assert len(state["stay_options"]) == 3
    assert all(day.open_day_compliant for day in state["itinerary"].days)
    assert all(
        0.2 <= day.buffer_hours / (12 - state["preferences"].work_hours_per_day) <= 0.3
        for day in state["itinerary"].days
        if state["preferences"].work_hours_per_day < 12
    )


def test_missing_destination_interrupts_and_resumes_into_the_graph() -> None:
    graph = create_workflow()
    config = {"configurable": {"thread_id": "destination-interrupt"}}
    initial = asyncio.run(
        graph.ainvoke(
            {"preferences": _preferences(destination=None), "conflicts": [], "retry_count": 0},
            config,
        )
    )

    prompt = _interrupt(initial)
    assert prompt["type"] == "destination"
    assert prompt["suggestions"]

    result = asyncio.run(
        graph.ainvoke(Command(resume={"destination": prompt["suggestions"][0]}), config)
    )

    assert result["preferences"].destination == prompt["suggestions"][0]
    assert result["itinerary"].days


def test_budget_overrun_interrupts_and_acceptance_is_recorded() -> None:
    graph = create_workflow()
    config = {"configurable": {"thread_id": "budget-interrupt"}}
    initial = asyncio.run(
        graph.ainvoke(
            {"preferences": _preferences(budget=10), "conflicts": [], "retry_count": 0},
            config,
        )
    )

    prompt = _interrupt(initial)
    assert prompt["type"] == "review"
    assert prompt["budget_report"]["over_budget"] is True

    result = asyncio.run(graph.ainvoke(Command(resume={"action": "approve"}), config))

    assert result["budget_approved"] is True
    assert result["budget_report"].over_budget is True


def test_missing_required_intake_fields_trigger_a_clarification_interrupt() -> None:
    graph = create_workflow()
    initial = asyncio.run(
        graph.ainvoke(
            {
                "preferences": UserPreferences(destination="Jaipur"),
                "conflicts": [],
                "retry_count": 0,
            },
            {"configurable": {"thread_id": "clarification-interrupt"}},
        )
    )

    prompt = _interrupt(initial)

    assert prompt["type"] == "clarification"
    assert {"origin", "start_date", "end_date", "budget"} == set(prompt["missing_fields"])


def test_sqlite_checkpoint_can_resume_an_interrupt_after_reopening() -> None:
    with TemporaryDirectory() as temporary_directory:
        database = Path(temporary_directory) / "travel.sqlite3"
        config = {"configurable": {"thread_id": "sqlite-destination"}}

        async def exercise_sqlite_checkpoints() -> tuple[dict[str, Any], str]:
            async with sqlite_checkpointer(database) as checkpointer:
                graph = create_workflow(checkpointer=checkpointer)
                initial = await graph.ainvoke(
                    {
                        "preferences": _preferences(destination=None),
                        "conflicts": [],
                        "retry_count": 0,
                    },
                    config,
                )
                suggestion = _interrupt(initial)["suggestions"][0]

            async with sqlite_checkpointer(database) as checkpointer:
                graph = create_workflow(checkpointer=checkpointer)
                result = await graph.ainvoke(Command(resume={"destination": suggestion}), config)
                return result, suggestion

        result, suggestion = asyncio.run(exercise_sqlite_checkpoints())
        assert result["preferences"].destination == suggestion
        assert result["itinerary"].days


def test_closed_venue_is_replaced_and_interrupts_for_human_review() -> None:
    settings = Settings(mcp_servers={"places": MCPServerConfig(command="unused")})

    async def invoker(*args: Any) -> dict[str, Any]:
        return {"places": [{"name": "Closed museum", "is_open": False}]}

    graph = create_workflow(manager=MCPManager(settings, invoker), settings=settings)
    state = asyncio.run(
        graph.ainvoke(
            {"preferences": _preferences(), "conflicts": [], "retry_count": 0},
            {"configurable": {"thread_id": "closed-venue"}},
        )
    )

    assert _interrupt(state)["type"] == "review"
    assert all(day.open_day_compliant for day in state["itinerary"].days)
    assert all(
        activity.is_open is not False
        for day in state["itinerary"].days
        for activity in day.activities
    )
