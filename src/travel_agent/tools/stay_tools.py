import math
from typing import Any

from travel_agent.state.schema import StayOption, UserPreferences
from travel_agent.tools.mcp_manager import MCPManager
from travel_agent.tools.web_search import web_search


async def search_stays(manager: MCPManager, preferences: UserPreferences) -> list[StayOption]:
    raw = await manager.call_tool(
        "stays",
        "search_stays",
        {
            "destination": preferences.destination,
            "check_in": preferences.start_date.isoformat() if preferences.start_date else None,
            "check_out": preferences.end_date.isoformat() if preferences.end_date else None,
            "tier": preferences.accommodation_tier,
            "travelers": preferences.travelers,
            "currency": preferences.currency,
        },
        fallback=lambda: web_search(
            f"{preferences.accommodation_tier} stays hotels reviews in {preferences.destination}",
            manager.settings.tavily_api_key.get_secret_value()
            if manager.settings.tavily_api_key
            else None,
        ),
    )
    options = _normalize_stays(raw, preferences)
    if not options:
        options = _planning_estimates(preferences)
        snippets = [
            item["content"]
            for item in (raw if isinstance(raw, list) else [])
            if isinstance(item, dict) and item.get("content")
        ]
        urls = [
            item["url"]
            for item in (raw if isinstance(raw, list) else [])
            if isinstance(item, dict) and item.get("url")
        ]
        sentiment = synthesize_review_sentiment(snippets)
        options = [
            option.model_copy(
                update={
                    "url": urls[index] if index < len(urls) else None,
                    "review_summary": sentiment,
                }
            )
            for index, option in enumerate(options)
        ]
    options.sort(key=lambda option: option.total_price)
    return options[:3]


def _normalize_stays(raw: Any, preferences: UserPreferences) -> list[StayOption]:
    if isinstance(raw, dict):
        raw = raw.get("options", raw.get("results", []))
    if not isinstance(raw, list):
        return []
    options = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        nightly = item.get("nightly_price", item.get("price"))
        total = item.get("total_price")
        if not isinstance(nightly, (int, float)) and not isinstance(total, (int, float)):
            continue
        nightly = float(nightly if nightly is not None else total / max(1, preferences.nights))
        total = float(total if total is not None else nightly * preferences.nights)
        try:
            options.append(
                StayOption(
                    name=str(item.get("name", item.get("title", "Stay option"))),
                    nightly_price=nightly,
                    total_price=total,
                    currency=str(item.get("currency", preferences.currency)),
                    rating=item.get("rating"),
                    area=str(item.get("area", "Area not provided")),
                    provider=str(item.get("provider", "MCP provider")),
                    live=bool(item.get("live", True)),
                    availability=str(item.get("availability", "unknown")),
                    review_summary=synthesize_review_sentiment(item.get("reviews", [])),
                    url=item.get("url"),
                )
            )
        except (TypeError, ValueError):
            continue
    return options


def _planning_estimates(preferences: UserPreferences) -> list[StayOption]:
    nightly_by_currency = {
        "USD": (45, 100, 175, 320),
        "EUR": (40, 90, 150, 280),
        "GBP": (35, 80, 140, 250),
        "INR": (1800, 3500, 6000, 12000),
        "JPY": (7000, 13000, 22000, 50000),
        "CAD": (55, 120, 210, 380),
        "AUD": (65, 140, 240, 420),
    }
    tier_index = ["budget", "mid-range", "comfort", "luxury"].index(preferences.accommodation_tier)
    base = nightly_by_currency.get(preferences.currency, (45, 100, 175, 320))[tier_index]
    rooms = math.ceil(preferences.travelers / 2)
    return [
        StayOption(
            name=f"{label} {preferences.accommodation_tier} stay estimate",
            nightly_price=round(base * factor * rooms, 2),
            total_price=round(base * factor * rooms * preferences.nights, 2),
            currency=preferences.currency,
            area="Choose a central area after confirming the destination",
            provider="Offline planning estimate",
            live=False,
            availability="not checked",
            review_summary="No verified reviews available; check recent independent reviews.",
        )
        for label, factor in (("Lower-range", 0.8), ("Typical", 1.0), ("Upper-range", 1.25))
    ]


def synthesize_review_sentiment(reviews: Any) -> str:
    if not isinstance(reviews, list) or not reviews:
        return "No verified reviews available."
    positive_terms = {"clean", "friendly", "great", "excellent", "quiet", "helpful"}
    negative_terms = {"dirty", "noisy", "rude", "poor", "unsafe", "overpriced"}
    text = " ".join(str(review).lower() for review in reviews)
    positive = sum(text.count(term) for term in positive_terms)
    negative = sum(text.count(term) for term in negative_terms)
    sentiment = (
        "mixed"
        if positive == negative
        else "mostly positive"
        if positive > negative
        else "cautionary"
    )
    return (
        f"Review keyword summary: {sentiment} ({len(reviews)} review snippets; "
        "verify source and recency)."
    )
