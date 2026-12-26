from typing import Any

from travel_agent.state.schema import Conflict, TravelState, UserPreferences
from travel_agent.tools.mcp_manager import MCPManager
from travel_agent.tools.transport_tools import search_transport


async def transport_node(state: TravelState, manager: MCPManager) -> dict[str, Any]:
    preferences = state["preferences"]
    if not isinstance(preferences, UserPreferences):
        preferences = UserPreferences.model_validate(preferences)
    options = await search_transport(manager, preferences)
    conflicts = list(state.get("conflicts", []))
    if options and all(
        option.availability.lower() in {"sold out", "unavailable"} for option in options
    ):
        conflicts.append(
            Conflict(
                kind="availability",
                message="All returned transport options are reported unavailable.",
                severity="blocking",
                resolution_required=True,
            )
        )
    return {"transport_options": options, "conflicts": conflicts}
