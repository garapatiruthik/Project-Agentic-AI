import asyncio
import logging
import uuid
from datetime import date, timedelta
from typing import Any

import streamlit as st
from langgraph.types import Command

from travel_agent.config.logging_config import configure_logging
from travel_agent.config.settings import get_settings
from travel_agent.state.schema import (
    AccommodationTier,
    BudgetReport,
    Itinerary,
    StayOption,
    TransportOption,
    UserPreferences,
)
from travel_agent.workflow.graph import create_workflow, sqlite_checkpointer

configure_logging()
logger = logging.getLogger(__name__)


@st.cache_resource
def _workflow() -> Any:
    settings = get_settings()
    if settings.sqlite_path:
        return None, settings
    return create_workflow(settings=settings), settings


async def _invoke_graph(value: Any, config: dict[str, Any]) -> dict[str, Any]:
    graph, settings = _workflow()
    if settings.sqlite_path:
        async with sqlite_checkpointer(settings.sqlite_path) as checkpointer:
            graph = create_workflow(settings=settings, checkpointer=checkpointer)
            return await graph.ainvoke(value, config)
    return await graph.ainvoke(value, config)


def _invoke(value: Any) -> dict[str, Any]:
    return asyncio.run(
        _invoke_graph(
            value,
            {"configurable": {"thread_id": st.session_state.thread_id}},
        )
    )


def _interrupt(state: dict[str, Any]) -> dict[str, Any] | None:
    values = state.get("__interrupt__", ())
    return values[0].value if values else None


def _save_state(state: dict[str, Any]) -> None:
    st.session_state.graph_state = state


def _render_intake() -> None:
    st.subheader("Plan a trip")
    with st.form("trip_preferences", border=True):
        origin = st.text_input("Starting city", key="origin_input")
        destination = st.text_input(
            "Destination (optional)",
            help="Leave blank to get destination suggestions.",
            key="destination_input",
        )
        dates_known = st.checkbox("I have travel dates", value=True, key="dates_known")
        start_date = None
        end_date = None
        if dates_known:
            start_date = st.date_input(
                "Departure date", value=date.today() + timedelta(days=30), key="start_date"
            )
            end_date = st.date_input(
                "Return date",
                value=date.today() + timedelta(days=33),
                min_value=start_date,
                key="end_date",
            )
        budget = st.number_input(
            "Total trip budget",
            min_value=0.0,
            value=0.0,
            step=50.0,
            help="Enter an amount greater than zero in the selected currency.",
            key="budget_input",
        )
        currency = st.selectbox(
            "Budget currency", ["USD", "EUR", "GBP", "INR", "JPY", "CAD", "AUD"], key="currency"
        )
        travelers = st.number_input(
            "Travelers", min_value=1, max_value=20, value=1, step=1, key="travelers"
        )
        interests = st.multiselect(
            "Interests",
            ["history", "temples", "food", "shopping", "nature", "art", "nightlife"],
            key="interests",
        )
        tiers: tuple[AccommodationTier, ...] = ("budget", "mid-range", "comfort", "luxury")
        tier = st.selectbox("Accommodation style", tiers, key="accommodation_tier")
        vibe = st.text_input("Trip pace or vibe", value="relaxed", key="vibe")
        work_hours = st.number_input(
            "Work hours per day",
            min_value=0.0,
            max_value=12.0,
            value=0.0,
            step=0.5,
            key="work_hours",
        )
        submitted = st.form_submit_button("Build my trip plan", type="primary")

    if submitted:
        try:
            preferences = UserPreferences(
                origin=origin or None,
                destination=destination or None,
                start_date=start_date,
                end_date=end_date,
                budget=budget if budget > 0 else None,
                currency=currency,
                travelers=int(travelers),
                interests=interests,
                accommodation_tier=tier,
                vibe=vibe,
                work_hours_per_day=work_hours,
            )
            st.session_state.messages.append(
                {"role": "user", "content": f"Plan my trip from {origin or 'my city'}."}
            )
            with st.status("Planning your trip", expanded=True) as status:
                state = _invoke({"preferences": preferences, "conflicts": [], "retry_count": 0})
                status.update(
                    label="Trip planning paused for your input or completed", state="complete"
                )
            _save_state(state)
            st.rerun()
        except Exception as exc:
            logger.exception("Unable to start travel planning")
            st.error(f"Unable to start planning: {exc}")


def _resume(answers: dict[str, Any]) -> None:
    try:
        state = _invoke(Command(resume=answers))
        _save_state(state)
        st.session_state.messages.append(
            {"role": "assistant", "content": "Your travel plan has been updated."}
        )
        st.rerun()
    except Exception as exc:
        logger.exception("Unable to resume travel planning")
        st.error(f"Unable to continue planning: {exc}")


def _render_clarification(interrupt: dict[str, Any]) -> None:
    st.info(interrupt.get("question", "A few more details are needed."))
    missing = interrupt.get("missing_fields", [])
    with st.form("clarification_form", border=True):
        answers: dict[str, Any] = {}
        if "origin" in missing:
            answers["origin"] = st.text_input("Starting city", key="clarify_origin")
        if "start_date" in missing:
            answers["start_date"] = st.date_input(
                "Departure date", value=date.today() + timedelta(days=30), key="clarify_start"
            )
        if "end_date" in missing:
            answers["end_date"] = st.date_input(
                "Return date", value=date.today() + timedelta(days=33), key="clarify_end"
            )
        if "budget" in missing:
            answers["budget"] = st.number_input(
                "Total trip budget", min_value=1.0, value=1500.0, step=50.0, key="clarify_budget"
            )
        if st.form_submit_button("Continue", type="primary"):
            _resume(answers)


def _render_destination(interrupt: dict[str, Any]) -> None:
    suggestions = interrupt.get("suggestions", [])
    st.info(interrupt.get("question", "Choose a destination."))
    with st.form("destination_form", border=True):
        destination = st.radio("Suggested destinations", suggestions)
        if st.form_submit_button("Use this destination", type="primary"):
            _resume({"destination": destination})


def _render_review(interrupt: dict[str, Any]) -> None:
    st.warning(interrupt.get("question", "Review the travel estimate."))
    report = interrupt.get("budget_report")
    if report:
        currency = report["currency"]
        st.metric(
            "Estimated trip total",
            f"{currency} {report['total']:,.2f}",
            delta=f"{currency} {report['remaining']:,.2f} remaining",
        )
    for conflict in interrupt.get("conflicts", []):
        st.warning(conflict["message"])

    transport = interrupt.get("transport_options", [])
    stays = interrupt.get("stay_options", [])
    with st.form("review_form", border=True):
        transport_index = st.selectbox(
            "Transport option",
            range(len(transport)),
            format_func=lambda index: (
                f"{transport[index]['name']} — {transport[index]['currency']} "
                f"{transport[index]['price']:,.2f}"
            ),
        )
        stay_index = st.selectbox(
            "Stay option",
            range(len(stays)),
            format_func=lambda index: (
                f"{stays[index]['name']} — {stays[index]['currency']} "
                f"{stays[index]['total_price']:,.2f}"
            ),
        )
        action = st.radio(
            "How would you like to proceed?",
            ["Recalculate with these choices", "Accept this plan", "Stop planning"],
        )
        if st.form_submit_button("Submit review", type="primary"):
            if action == "Recalculate with these choices":
                _resume(
                    {
                        "action": "recheck",
                        "transport_index": transport_index,
                        "stay_index": stay_index,
                    }
                )
            elif action == "Accept this plan":
                _resume({"action": "approve"})
            else:
                _resume({"action": "stop"})


def _render_itinerary(itinerary: Itinerary) -> None:
    st.markdown(itinerary.planning_note)
    st.caption(
        f"Schedule buffer: {itinerary.buffer_ratio:.0%} of the usable day. "
        "Unverified hours and ticket availability are labeled."
    )
    for day in itinerary.days:
        with st.card(f"{day.date:%A, %B %d} · {day.theme}"):
            if day.work_block_hours:
                st.markdown(f"**Work block:** {day.work_block_hours:g} hours")
            for activity in day.activities:
                st.markdown(
                    f"- **{activity.start_time} · {activity.title}** "
                    f"({activity.duration_hours:g}h) — {activity.description}"
                )
                if activity.is_open is False:
                    st.warning("This place reports closed for the planned date.")
                elif activity.is_open is None and activity.place:
                    st.caption("Opening hours not verified.")
                if activity.source_url:
                    st.link_button(
                        "Check place information",
                        activity.source_url,
                        key=f"place_{activity.source_url}_{day.date}",
                    )
                if activity.ticket_status.lower() not in {"available", "confirmed"}:
                    st.caption(f"Ticket status: {activity.ticket_status}.")
            st.caption(f"Unscheduled buffer: {day.buffer_hours:g} hours")


def _render_budget(report: BudgetReport, approved: bool) -> None:
    columns = st.columns(3)
    columns[0].metric("Estimated total", f"{report.currency} {report.total:,.2f}")
    columns[1].metric("Budget", f"{report.currency} {report.budget:,.2f}")
    columns[2].metric("Remaining", f"{report.currency} {report.remaining:,.2f}")
    if report.over_budget and approved:
        st.warning("You accepted this plan even though its estimate exceeds the budget.")
    elif report.over_budget:
        st.error("The estimate is over budget. Review the options or increase the budget.")
    elif report.remaining < report.budget * 0.1:
        st.warning("Less than 10% of the budget remains after the contingency reserve.")
    else:
        st.success("The current estimate is within budget, including contingency.")
    with st.container(border=True):
        st.markdown(f"- Transport: **{report.currency} {report.transport:,.2f}**")
        st.markdown(f"- Accommodation: **{report.currency} {report.accommodation:,.2f}**")
        st.markdown(f"- Daily allowance: **{report.currency} {report.daily_allowance:,.2f}**")
        st.markdown(f"- Activities: **{report.currency} {report.activities:,.2f}**")
        st.markdown(f"- 25% contingency: **{report.currency} {report.contingency:,.2f}**")


def _render_options(state: dict[str, Any]) -> None:
    transport: list[TransportOption] = state.get("transport_options", [])
    stays: list[StayOption] = state.get("stay_options", [])
    st.subheader("Transport options")
    for option in transport:
        with st.card(option.name):
            st.markdown(f"**{option.currency} {option.price:,.2f}** · {option.mode.title()}")
            st.caption(
                f"{option.provider} · {option.availability} · "
                f"{'Live result' if option.live else 'Estimate only'}"
            )
            if option.url:
                st.link_button("View source", option.url)
    st.subheader("Stays")
    for option in stays:
        with st.card(option.name):
            st.markdown(
                f"**{option.currency} {option.total_price:,.2f} total** · "
                f"{option.currency} {option.nightly_price:,.2f}/night"
            )
            st.caption(
                f"{option.area} · {option.provider} · "
                f"{'Live result' if option.live else 'Estimate only'}"
            )
            st.write(option.review_summary)
            if option.url:
                st.link_button("View source", option.url)


def _render_results(state: dict[str, Any]) -> None:
    preferences = state.get("preferences")
    if preferences:
        st.subheader(
            f"{preferences.origin or 'Origin not set'} → "
            f"{preferences.destination or 'Destination not set'}"
        )
    interrupt = _interrupt(state)
    if interrupt:
        if interrupt.get("type") == "clarification":
            _render_clarification(interrupt)
        elif interrupt.get("type") == "destination":
            _render_destination(interrupt)
        elif interrupt.get("type") == "review":
            _render_review(interrupt)
        return

    if not state.get("itinerary"):
        return
    tabs = st.tabs(["Itinerary", "Budget", "Transport & stays", "Advisories"])
    with tabs[0]:
        _render_itinerary(state["itinerary"])
    with tabs[1]:
        _render_budget(state["budget_report"], state.get("budget_approved", False))
    with tabs[2]:
        _render_options(state)
    with tabs[3]:
        for advisory in state.get("advisories", []):
            with st.card(advisory.title):
                st.write(advisory.detail)
                st.caption(f"{advisory.severity.title()} · {advisory.source}")
                for index, source in enumerate(advisory.sources):
                    st.link_button(
                        f"Review source {index + 1}",
                        source,
                        key=f"advisory_{advisory.kind}_{index}",
                    )


def main() -> None:
    st.set_page_config(page_title="Travel Planner", page_icon=":material/map:", layout="wide")
    st.title("Travel Planner")
    st.write(
        "Build a flexible itinerary with transparent budget estimates, travel advisories, "
        "and human review when decisions need your input."
    )
    st.session_state.setdefault("thread_id", uuid.uuid4().hex)
    st.session_state.setdefault("messages", [])
    st.session_state.setdefault("graph_state", {})
    with st.expander("Planning data and privacy", expanded=False):
        st.write(
            "Live transport, stay, maps, and advisory data require configured MCP servers "
            "or a Tavily search key. Without them, prices and listings are clearly marked "
            "as offline planning estimates. Configure credentials in your local .env file."
        )
    _render_intake()
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.write(message["content"])
    _render_results(st.session_state.graph_state)


main()
