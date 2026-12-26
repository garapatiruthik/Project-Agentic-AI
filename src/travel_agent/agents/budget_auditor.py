from typing import Any

from travel_agent.state.schema import (
    BudgetReport,
    Conflict,
    Itinerary,
    StayOption,
    TransportOption,
    TravelState,
    UserPreferences,
)

_DAILY_ALLOWANCE_PER_PERSON = {
    "USD": 20,
    "EUR": 18,
    "GBP": 16,
    "INR": 1000,
    "JPY": 3500,
    "CAD": 25,
    "AUD": 25,
}


def calculate_budget(
    preferences: UserPreferences,
    transport: TransportOption,
    stay: StayOption,
    itinerary: Itinerary,
    contingency_ratio: float = 0.25,
) -> BudgetReport:
    if preferences.budget is None:
        raise ValueError("A total budget is required before auditing costs.")
    if not 0 <= contingency_ratio <= 1:
        raise ValueError("The contingency ratio must be between 0 and 1.")
    transport_cost = transport.price
    accommodation_cost = stay.total_price
    daily_allowance = (
        _DAILY_ALLOWANCE_PER_PERSON.get(preferences.currency, 20)
        * preferences.trip_days
        * preferences.travelers
    )
    activities_cost = sum(
        activity.cost_per_person * preferences.travelers
        for day in itinerary.days
        for activity in day.activities
    )
    subtotal = transport_cost + accommodation_cost + daily_allowance + activities_cost
    contingency = subtotal * contingency_ratio
    total = subtotal + contingency
    return BudgetReport(
        currency=preferences.currency,
        transport=round(transport_cost, 2),
        accommodation=round(accommodation_cost, 2),
        daily_allowance=round(daily_allowance, 2),
        activities=round(activities_cost, 2),
        contingency=round(contingency, 2),
        total=round(total, 2),
        budget=preferences.budget,
        remaining=round(preferences.budget - total, 2),
        over_budget=total > preferences.budget,
    )


def budget_auditor(state: TravelState) -> dict[str, Any]:
    preferences = state["preferences"]
    if not isinstance(preferences, UserPreferences):
        preferences = UserPreferences.model_validate(preferences)
    options = state.get("transport_options", [])
    stays = state.get("stay_options", [])
    transport = state.get("selected_transport") or (options[0] if options else None)
    stay = state.get("selected_stay") or (stays[0] if stays else None)
    itinerary = state.get("itinerary")
    if not isinstance(transport, TransportOption) or not isinstance(stay, StayOption):
        raise ValueError("Transport and accommodation estimates are needed for a budget audit.")
    if not isinstance(itinerary, Itinerary):
        raise ValueError("An itinerary is needed for a budget audit.")
    report = calculate_budget(preferences, transport, stay, itinerary)
    conflicts = [
        conflict
        for conflict in state.get("conflicts", [])
        if not (isinstance(conflict, Conflict) and conflict.kind == "budget")
    ]
    if report.over_budget:
        conflicts.append(
            Conflict(
                kind="budget",
                message=(
                    f"Estimated total {report.currency} {report.total:,.2f} exceeds "
                    f"the budget by {report.currency} {abs(report.remaining):,.2f}, "
                    "including a 25% contingency."
                ),
                severity="blocking",
                resolution_required=True,
            )
        )
    return {
        "budget_report": report,
        "conflicts": conflicts,
        "selected_transport": transport,
        "selected_stay": stay,
        "budget_approved": not report.over_budget,
    }
