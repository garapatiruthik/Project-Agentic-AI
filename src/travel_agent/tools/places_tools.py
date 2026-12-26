from datetime import date
from typing import Any

from travel_agent.tools.mcp_manager import MCPManager
from travel_agent.tools.web_search import web_search


async def lookup_places(
    manager: MCPManager,
    destination: str,
    visit_date: date,
    interests: list[str],
) -> list[dict[str, Any]]:
    result = await manager.call_tool(
        "places",
        "search_places",
        {
            "destination": destination,
            "date": visit_date.isoformat(),
            "interests": interests,
            "include_opening_hours": True,
            "include_ticket_availability": True,
        },
        fallback=lambda: web_search(
            f"opening hours tickets {destination} {visit_date.isoformat()} {' '.join(interests)}",
            manager.settings.tavily_api_key.get_secret_value()
            if manager.settings.tavily_api_key
            else None,
        ),
    )
    if isinstance(result, dict):
        result = result.get("places", result.get("results", []))
    return [item for item in result if isinstance(item, dict)] if isinstance(result, list) else []


async def get_route(
    manager: MCPManager,
    origin: str,
    destination: str,
) -> dict[str, Any] | None:
    result = await manager.call_tool(
        "maps",
        "get_route",
        {"origin": origin, "destination": destination, "travel_mode": "transit"},
        fallback=lambda: None,
    )
    return result if isinstance(result, dict) else None
