from typing import Any

from langgraph.types import interrupt

from travel_agent.state.schema import TravelState


def hitl_resolver(state: TravelState) -> dict[str, Any]:
    report = state.get("budget_report")
    response = interrupt(
        {
            "type": "review",
            "question": "Review the estimate conflicts before finalizing this plan.",
            "conflicts": [
                conflict.model_dump(mode="json") for conflict in state.get("conflicts", [])
            ],
            "budget_report": report.model_dump(mode="json") if report else None,
            "transport_options": [
                option.model_dump(mode="json") for option in state.get("transport_options", [])
            ],
            "stay_options": [
                option.model_dump(mode="json") for option in state.get("stay_options", [])
            ],
            "retry_count": state.get("retry_count", 0),
            "max_retries": 2,
        }
    )
    if not isinstance(response, dict):
        raise ValueError("Review response must be a mapping.")
    resolution = response.get("action")
    transport_options = state.get("transport_options", [])
    stay_options = state.get("stay_options", [])
    updates: dict[str, Any] = {
        "human_resolution": response,
        "retry_count": state.get("retry_count", 0),
    }
    if resolution == "recheck":
        transport_index = response.get("transport_index")
        stay_index = response.get("stay_index")
        if transport_index is not None:
            if not isinstance(transport_index, int) or not 0 <= transport_index < len(
                transport_options
            ):
                raise ValueError("Selected transport option is out of range.")
            updates["selected_transport"] = transport_options[transport_index]
        if stay_index is not None:
            if not isinstance(stay_index, int) or not 0 <= stay_index < len(stay_options):
                raise ValueError("Selected stay option is out of range.")
            updates["selected_stay"] = stay_options[stay_index]
        updates["retry_count"] += 1
        updates["budget_approved"] = False
    elif resolution == "approve":
        updates["budget_approved"] = True
    elif resolution == "stop":
        updates["budget_approved"] = False
    else:
        raise ValueError("Review action must be 'approve', 'recheck', or 'stop'.")
    return updates
