from typing import Any

from langgraph.types import interrupt

from travel_agent.state.schema import TravelState, UserPreferences

_REQUIRED_FIELDS = ("origin", "start_date", "end_date", "budget")
_FIELD_LABELS = {
    "origin": "starting city",
    "start_date": "departure date",
    "end_date": "return date",
    "budget": "total budget",
}


def _preferences(state: TravelState) -> UserPreferences:
    raw = state.get("preferences", {})
    return raw if isinstance(raw, UserPreferences) else UserPreferences.model_validate(raw)


def _missing(preferences: UserPreferences) -> list[str]:
    return [name for name in _REQUIRED_FIELDS if getattr(preferences, name) is None]


def intake_node(state: TravelState) -> dict[str, Any]:
    preferences = _preferences(state)
    missing = _missing(preferences)
    while missing:
        labels = ", ".join(_FIELD_LABELS[name] for name in missing)
        answers = interrupt(
            {
                "type": "clarification",
                "question": f"To plan your trip, please provide your {labels}.",
                "missing_fields": missing,
            }
        )
        if not isinstance(answers, dict):
            raise ValueError("Clarification response must be a mapping of field names to values.")
        preferences = UserPreferences.model_validate({**preferences.model_dump(), **answers})
        missing = _missing(preferences)
    return {"preferences": preferences, "intake_question": {}}
