from datetime import date
from typing import Any

from travel_agent.state.schema import Advisory, UserPreferences
from travel_agent.tools.mcp_manager import MCPManager
from travel_agent.tools.web_search import web_search


async def get_advisories(
    manager: MCPManager,
    preferences: UserPreferences,
) -> list[Advisory]:
    result = await manager.call_tool(
        "advisory",
        "get_travel_advisories",
        {
            "destination": preferences.destination,
            "start_date": preferences.start_date.isoformat() if preferences.start_date else None,
            "end_date": preferences.end_date.isoformat() if preferences.end_date else None,
            "interests": preferences.interests,
        },
        fallback=lambda: web_search(
            f"travel safety weather cultural etiquette {preferences.destination} "
            f"{date.today().year}",
            manager.settings.tavily_api_key.get_secret_value()
            if manager.settings.tavily_api_key
            else None,
        ),
    )
    advisories = _normalize_advisories(result)
    if advisories:
        return advisories
    sources = [
        item["url"]
        for item in (result if isinstance(result, list) else [])
        if isinstance(item, dict) and item.get("url")
    ]
    return [
        Advisory(
            kind="culture",
            title="Check local cultural and dress expectations",
            detail=(
                "For religious sites, verify current dress rules before arrival; "
                "carry modest clothing and follow posted photography guidance."
            ),
            sources=sources[:2],
        ),
        Advisory(
            kind="weather",
            title="Review the local forecast and hydration needs",
            detail=(
                "Forecasts are not connected in offline mode. Check a current forecast, "
                "carry water in hot weather, and plan shade or indoor breaks."
            ),
            severity="warning",
            sources=sources[:2],
        ),
        Advisory(
            kind="tickets",
            title="Confirm timed-entry and ticket availability",
            detail=(
                "Opening hours and ticket inventory have not been checked. Verify official "
                "venue pages before travelling and reserve timed-entry tickets where required."
            ),
            severity="warning",
            sources=sources[:2],
        ),
        Advisory(
            kind="local_norms",
            title="Check local transport and service norms",
            detail="Confirm local payment methods, transit hours, tipping customs, and closures.",
            sources=sources[:2],
        ),
        Advisory(
            kind="safety",
            title="Use current official safety guidance",
            detail=(
                "Review official travel advisories and local emergency contacts; "
                "keep copies of essential documents and use reputable transport."
            ),
            severity="warning",
            sources=sources[:2],
        ),
    ]


def _normalize_advisories(raw: Any) -> list[Advisory]:
    if isinstance(raw, dict):
        raw = raw.get("advisories", raw.get("results", []))
    if not isinstance(raw, list):
        return []
    items = []
    for item in raw:
        if isinstance(item, dict) and item.get("kind") in {
            "culture",
            "weather",
            "tickets",
            "local_norms",
            "safety",
        }:
            items.append(Advisory.model_validate(item))
    return items
