from typing import Any

from langgraph.types import interrupt

from travel_agent.state.schema import TravelState, UserPreferences
from travel_agent.tools.mcp_manager import MCPManager


async def discovery_node(state: TravelState, manager: MCPManager) -> dict[str, Any]:
    raw_preferences = state["preferences"]
    preferences = (
        raw_preferences
        if isinstance(raw_preferences, UserPreferences)
        else UserPreferences.model_validate(raw_preferences)
    )
    if preferences.destination:
        return {"preferences": preferences, "destination_suggestions": []}

    suggestions = await manager.call_tool(
        "discovery",
        "suggest_destinations",
        {
            "origin": preferences.origin,
            "interests": preferences.interests,
            "trip_days": preferences.trip_days,
            "currency": preferences.currency,
        },
        fallback=lambda: _offline_suggestions(preferences),
    )
    if isinstance(suggestions, dict):
        suggestions = suggestions.get("destinations", [])
    if not isinstance(suggestions, list):
        suggestions = []
    suggestions = [
        str(item.get("name", item)) if isinstance(item, dict) else str(item) for item in suggestions
    ][:5]
    if not suggestions:
        raise ValueError("Destination discovery returned no suggestions.")
    choice = interrupt(
        {
            "type": "destination",
            "question": "Choose a destination to continue planning.",
            "suggestions": suggestions,
        }
    )
    destination = choice.get("destination") if isinstance(choice, dict) else None
    if destination not in suggestions:
        raise ValueError("Choose one of the suggested destinations.")
    preferences = preferences.model_copy(update={"destination": destination})
    return {"preferences": preferences, "destination_suggestions": suggestions}


def _offline_suggestions(preferences: UserPreferences) -> list[str]:
    interests = {interest.lower() for interest in preferences.interests}
    if "europe" in interests:
        return ["Lisbon", "Prague", "Vienna"]
    if interests.intersection({"temple", "culture", "history"}):
        return ["Jaipur", "Varanasi", "Udaipur"]
    if interests.intersection({"food", "foodie", "shopping"}):
        return ["Singapore", "Bangkok", "Istanbul"]
    return ["Lisbon", "Kyoto", "Vancouver"]
