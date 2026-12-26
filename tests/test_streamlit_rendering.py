from unittest.mock import MagicMock

import pytest

from app import streamlit_app
from travel_agent.state.schema import BudgetReport


@pytest.mark.parametrize(
    ("approved", "message_method"),
    [(False, "error"), (True, "warning")],
)
def test_over_budget_message_reflects_human_approval(
    monkeypatch: pytest.MonkeyPatch, approved: bool, message_method: str
) -> None:
    ui = MagicMock()
    ui.columns.return_value = [MagicMock(), MagicMock(), MagicMock()]
    monkeypatch.setattr(streamlit_app, "st", ui)
    report = BudgetReport(
        currency="INR",
        transport=100,
        accommodation=200,
        daily_allowance=50,
        activities=25,
        contingency=93.75,
        total=468.75,
        budget=400,
        remaining=-68.75,
        over_budget=True,
    )

    streamlit_app._render_budget(report, approved)

    getattr(ui, message_method).assert_called_once()
    getattr(ui, "warning" if message_method == "error" else "error").assert_not_called()
