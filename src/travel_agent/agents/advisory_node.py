from typing import Any

from travel_agent.state.schema import TravelState, UserPreferences
from travel_agent.tools.advisory_tools import get_advisories
from travel_agent.tools.mcp_manager import MCPManager


async def advisory_node(state: TravelState, manager: MCPManager) -> dict[str, Any]:
    preferences = state["preferences"]
    if not isinstance(preferences, UserPreferences):
        preferences = UserPreferences.model_validate(preferences)
    advisories = await get_advisories(manager, preferences)
    return {"advisories": advisories}
