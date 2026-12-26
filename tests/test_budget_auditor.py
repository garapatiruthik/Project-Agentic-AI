from datetime import date

import pytest

from travel_agent.agents.budget_auditor import calculate_budget
from travel_agent.state.schema import (
    Activity,
    DayPlan,
    Itinerary,
    StayOption,
    TransportOption,
    UserPreferences,
)


def _sample_inputs(budget: float) -> tuple:
    preferences = UserPreferences(
        origin="Delhi",
        destination="Jaipur",
        start_date=date(2027, 1, 1),
        end_date=date(2027, 1, 2),
        budget=budget,
        travelers=2,
    )
    transport = TransportOption(name="Rail estimate", mode="train", price=300)
    stay = StayOption(name="Stay estimate", nightly_price=400, total_price=400)
    itinerary = Itinerary(
        destination="Jaipur",
        days=[
            DayPlan(
                date=date(2027, 1, 1),
                theme="Food",
                activities=[
                    Activity(
                        title="Market visit",
                        category="food",
                        start_time="10:00",
                        duration_hours=2,
                        description="A flexible market visit.",
                        cost_per_person=25,
                    )
                ],
            )
        ],
    )
    return preferences, transport, stay, itinerary


def test_budget_math_includes_allowance_and_contingency_deterministically() -> None:
    preferences, transport, stay, itinerary = _sample_inputs(1150)

    report = calculate_budget(preferences, transport, stay, itinerary)

    assert report.transport == 300
    assert report.accommodation == 400
    assert report.daily_allowance == 80
    assert report.activities == 50
    assert report.contingency == 207.5
    assert report.total == 1037.5
    assert report.remaining == 112.5
    assert not report.over_budget


def test_budget_audit_flags_an_overrun_including_contingency() -> None:
    preferences, transport, stay, itinerary = _sample_inputs(1000)

    report = calculate_budget(preferences, transport, stay, itinerary)

    assert report.over_budget
    assert report.remaining == -37.5


def test_budget_rejects_invalid_contingency_ratio() -> None:
    preferences, transport, stay, itinerary = _sample_inputs(1150)

    with pytest.raises(ValueError, match="contingency ratio"):
        calculate_budget(preferences, transport, stay, itinerary, contingency_ratio=1.1)
