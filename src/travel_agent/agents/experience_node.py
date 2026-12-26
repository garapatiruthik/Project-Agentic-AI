import asyncio
from datetime import datetime, timedelta
from math import ceil
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq

from travel_agent.config.settings import Settings, get_settings
from travel_agent.state.schema import (
    Activity,
    Conflict,
    DayPlan,
    Itinerary,
    TravelState,
    UserPreferences,
)
from travel_agent.tools.mcp_manager import MCPManager
from travel_agent.tools.places_tools import get_route, lookup_places


async def experience_node(
    state: TravelState,
    manager: MCPManager,
    settings: Settings | None = None,
) -> dict[str, Any]:
    preferences = state["preferences"]
    if not isinstance(preferences, UserPreferences):
        preferences = UserPreferences.model_validate(preferences)
    if not preferences.start_date or not preferences.end_date or not preferences.destination:
        raise ValueError("Dates and a destination are required before building an itinerary.")

    dates = [preferences.start_date + timedelta(days=day) for day in range(preferences.trip_days)]
    place_results = await asyncio.gather(
        *(
            lookup_places(manager, preferences.destination, day, preferences.interests)
            for day in dates
        )
    )
    route_results = await asyncio.gather(
        *(_route_for_day(manager, preferences.destination, places) for places in place_results)
    )
    days = [
        _build_day(preferences, day, places, route)
        for day, places, route in zip(dates, place_results, route_results, strict=True)
    ]
    itinerary = Itinerary(
        destination=preferences.destination,
        days=days,
        buffer_ratio=0.25,
        data_sources=["Configured places MCP" if any(place_results) else "Planning suggestions"],
    )
    configured = settings or get_settings()
    if configured.groq_api_key:
        model = ChatGroq(
            model=configured.groq_model,
            api_key=configured.groq_api_key.get_secret_value(),
            temperature=0.2,
        )
        response = await model.ainvoke(
            [
                SystemMessage(
                    content=(
                        "Write a concise travel-plan note using only the provided facts. "
                        "Do not invent venue hours, ticket status, prices, or safety facts."
                    )
                ),
                HumanMessage(
                    content=(
                        f"Destination: {preferences.destination}; interests: "
                        f"{preferences.interests}; days: {len(days)}; work hours/day: "
                        f"{preferences.work_hours_per_day}; data status: "
                        f"{itinerary.data_sources}."
                    )
                ),
            ]
        )
        itinerary.planning_note = str(response.content)
    else:
        itinerary.planning_note = (
            "This itinerary is a planning draft. Opening hours and ticket inventory are "
            "unverified unless a configured places provider supplied them. Offline prices "
            "are broad planning estimates, not live quotes or currency conversions."
        )
    conflicts = list(state.get("conflicts", []))
    if any(place.get("is_open") is False for places in place_results for place in places):
        conflicts.append(
            Conflict(
                kind="availability",
                message=(
                    "A suggested venue is reported closed on a planned visit date; "
                    "a flexible alternative is shown in the itinerary."
                ),
                severity="blocking",
                resolution_required=True,
            )
        )
    return {"itinerary": itinerary, "conflicts": conflicts}


def _build_day(
    preferences: UserPreferences,
    visit_date: Any,
    places: list[dict[str, Any]],
    route: dict[str, Any] | None,
) -> DayPlan:
    candidate = next(
        (place for place in places if place.get("is_open") is True),
        places[0] if places else {},
    )
    closed = bool(candidate and candidate.get("is_open") is False)
    interest = preferences.interests[0] if preferences.interests else "local culture"
    location = candidate.get("name") or candidate.get("title") or preferences.destination
    activity_source = (
        str(candidate.get("source", "provider result")) if candidate else "planning suggestion"
    )
    work_hours = preferences.work_hours_per_day
    available_hours = 12.0 - work_hours
    activity_hours = available_hours * 0.75
    if closed:
        first_activity = Activity(
            title=f"Flexible {interest} alternative",
            category=interest,
            start_time="09:00",
            duration_hours=2.5,
            description="The suggested venue reports closed; use an unbooked nearby alternative.",
        )
    else:
        first_activity = Activity(
            title=f"Explore {interest} highlights",
            category=interest,
            start_time="09:00",
            duration_hours=2.5,
            description=(
                f"Plan a flexible visit around {location}; verify opening hours and "
                f"accessibility before setting out.{_route_note(route)}"
            ),
            place=str(location) if candidate else None,
            is_open=candidate.get("is_open") if candidate else None,
            ticket_status=str(candidate.get("ticket_status", "not checked")),
            source=activity_source,
            source_url=candidate.get("url"),
        )
    candidates = [
        (first_activity, 2.5),
        (
            Activity(
                title="Local lunch",
                category="food",
                start_time="12:00",
                duration_hours=1.25,
                description=(
                    "Choose a nearby restaurant after checking current hours and dietary needs."
                ),
            ),
            1.25,
        ),
        (
            Activity(
                title="Neighborhood walk and shopping",
                category="shopping",
                start_time="15:00",
                duration_hours=1.5,
                description="Keep this unbooked so the route can adapt to weather and energy.",
            ),
            1.5,
        ),
    ]
    activities = []
    remaining_hours = activity_hours
    current_time = min(18, 9 + int(work_hours))
    for activity, planned_duration in candidates:
        duration = min(planned_duration, remaining_hours)
        if duration <= 0:
            break
        activities.append(
            activity.model_copy(
                update={
                    "start_time": datetime.strptime(f"{current_time:02d}:00", "%H:%M").strftime(
                        "%H:%M"
                    ),
                    "duration_hours": round(duration, 2),
                }
            )
        )
        remaining_hours -= duration
        current_time += ceil(duration + 0.25)
    buffer_hours = round(available_hours * 0.25, 2)
    return DayPlan(
        date=visit_date,
        theme=f"{interest.title()} and local food",
        activities=activities,
        work_block_hours=work_hours,
        buffer_hours=buffer_hours,
        open_day_compliant=all(activity.is_open is not False for activity in activities),
    )


async def _route_for_day(
    manager: MCPManager,
    destination: str,
    places: list[dict[str, Any]],
) -> dict[str, Any] | None:
    candidate = next((place for place in places if place.get("is_open") is True), None)
    if candidate is None and places and places[0].get("is_open") is not False:
        candidate = places[0]
    if candidate is None:
        return None
    location = candidate.get("name") or candidate.get("title")
    if not location:
        return None
    return await get_route(manager, destination, str(location))


def _route_note(route: dict[str, Any] | None) -> str:
    if not route:
        return ""
    distance = route.get("distance")
    duration = route.get("duration")
    if not distance and not duration:
        return ""
    return (
        f" Route estimate: {distance or 'distance unavailable'}, "
        f"{duration or 'duration unavailable'}."
    )
