import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

from langgraph.types import Command

from travel_agent.state.schema import AdvisoryKind, UserPreferences
from travel_agent.workflow.graph import create_workflow

DATASET = Path(__file__).with_name("golden_dataset.json")
REQUIRED_ADVISORIES: set[AdvisoryKind] = {
    "culture",
    "weather",
    "tickets",
    "local_norms",
    "safety",
}


async def evaluate_scenario(scenario: dict[str, Any]) -> dict[str, Any]:
    preferences = UserPreferences(
        origin=scenario["origin"],
        destination=scenario["destination"],
        start_date=date.fromisoformat(scenario["start_date"]),
        end_date=date.fromisoformat(scenario["end_date"]),
        budget=scenario["budget"],
        currency=scenario["currency"],
        travelers=scenario["travelers"],
        interests=scenario["interests"],
        accommodation_tier=scenario["accommodation_tier"],
        work_hours_per_day=scenario["work_hours_per_day"],
    )
    graph = create_workflow()
    config = {"configurable": {"thread_id": f"eval-{scenario['name']}"}}
    result = await graph.ainvoke(
        {"preferences": preferences, "conflicts": [], "retry_count": 0},
        config,
    )
    while result.get("__interrupt__"):
        prompt = result["__interrupt__"][0].value
        if prompt["type"] == "destination":
            response = {"destination": prompt["suggestions"][0]}
        elif prompt["type"] == "clarification":
            response = {
                key: getattr(preferences, key)
                for key in prompt["missing_fields"]
                if getattr(preferences, key) is not None
            }
        elif prompt["type"] == "review":
            response = {"action": "approve"}
        else:
            raise ValueError(f"Unexpected graph interrupt: {prompt['type']}")
        result = await graph.ainvoke(Command(resume=response), config)
    return score_scenario(scenario["name"], result)


def score_scenario(name: str, result: dict[str, Any]) -> dict[str, Any]:
    itinerary = result["itinerary"]
    report = result["budget_report"]
    preferences = result["preferences"]
    advisory_kinds = {item.kind for item in result["advisories"]}
    buffer_ratios = [
        day.buffer_hours / (12 - preferences.work_hours_per_day)
        for day in itinerary.days
        if preferences.work_hours_per_day < 12
    ]
    checks = {
        "budget_adherence": not report.over_budget,
        "open_day_compliance": all(day.open_day_compliant for day in itinerary.days),
        "buffer_ratio": bool(buffer_ratios) and all(0.2 <= ratio <= 0.3 for ratio in buffer_ratios),
        "advisory_completeness": REQUIRED_ADVISORIES.issubset(advisory_kinds),
    }
    return {"scenario": name, "checks": checks, "passed": all(checks.values())}


async def main() -> int:
    scenarios = json.loads(DATASET.read_text(encoding="utf-8"))
    results = [await evaluate_scenario(scenario) for scenario in scenarios]
    print(json.dumps(results, indent=2))
    return 0 if all(result["passed"] for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
