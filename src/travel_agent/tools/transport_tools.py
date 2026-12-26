import math
from typing import Any

from travel_agent.state.schema import TransportMode, TransportOption, UserPreferences
from travel_agent.tools.mcp_manager import MCPManager
from travel_agent.tools.web_search import web_search


async def search_transport(
    manager: MCPManager,
    preferences: UserPreferences,
) -> list[TransportOption]:
    arguments = {
        "origin": preferences.origin,
        "destination": preferences.destination,
        "departure_date": preferences.start_date.isoformat() if preferences.start_date else None,
        "return_date": preferences.end_date.isoformat() if preferences.end_date else None,
        "travelers": preferences.travelers,
        "currency": preferences.currency,
        "modes": ["flight", "train", "bus"],
    }
    raw = await manager.call_tool(
        "transport",
        "search_transport",
        arguments,
        fallback=lambda: web_search(
            f"transport prices {preferences.origin} to {preferences.destination} "
            f"{preferences.start_date}",
            manager.settings.tavily_api_key.get_secret_value()
            if manager.settings.tavily_api_key
            else None,
        ),
    )
    options = _normalize_options(raw, preferences.currency)
    if not options:
        options = _planning_estimates(preferences)
        urls = [
            item["url"]
            for item in (raw if isinstance(raw, list) else [])
            if isinstance(item, dict) and item.get("url")
        ]
        options = [
            option.model_copy(update={"url": urls[index]}) if index < len(urls) else option
            for index, option in enumerate(options)
        ]
    options.sort(key=lambda option: option.price)
    return options[:3]


def _normalize_options(raw: Any, currency: str) -> list[TransportOption]:
    if isinstance(raw, dict):
        raw = raw.get("options", raw.get("results", []))
    if not isinstance(raw, list):
        return []
    options: list[TransportOption] = []
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("price"), (int, float)):
            continue
        try:
            options.append(
                TransportOption(
                    name=str(item.get("name", item.get("title", "Transport option"))),
                    mode=item.get("mode", "flight"),
                    price=float(item["price"]),
                    currency=str(item.get("currency", currency)),
                    duration=str(item.get("duration", "Not provided")),
                    provider=str(item.get("provider", "MCP provider")),
                    live=bool(item.get("live", True)),
                    availability=str(item.get("availability", "unknown")),
                    url=item.get("url"),
                    notes=item.get("notes", []),
                )
            )
        except (TypeError, ValueError):
            continue
    return options


def _planning_estimates(preferences: UserPreferences) -> list[TransportOption]:
    passengers = preferences.travelers
    prices = {
        "USD": (45, 90, 240),
        "EUR": (40, 85, 210),
        "GBP": (35, 75, 190),
        "INR": (1800, 4200, 13000),
        "JPY": (7000, 14000, 36000),
        "CAD": (60, 115, 320),
        "AUD": (65, 125, 350),
    }.get(preferences.currency, (45, 90, 240))
    modes: tuple[TransportMode, ...] = ("bus", "train", "flight")
    return [
        TransportOption(
            name=f"Estimated {mode} fare (not a live quote)",
            mode=mode,
            price=round(prices[index] * passengers, 2),
            currency=preferences.currency,
            provider="Offline planning estimate",
            live=False,
            availability="not checked",
            notes=["Replace with a configured transport MCP for current fares and availability."],
        )
        for index, mode in enumerate(modes)
    ]


def estimate_room_count(preferences: UserPreferences) -> int:
    return math.ceil(preferences.travelers / 2)
