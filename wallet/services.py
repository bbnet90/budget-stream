from __future__ import annotations

from datetime import date
from math import isfinite
import re


def positive_amount(amount: float | str, label: str) -> float:
    text = str(amount).strip()
    # One comma with 1-2 digits after it is a decimal comma. "1,250" is unclear, so it is refused.
    if re.fullmatch(r"[+-]?\d+,\d{1,2}", text):
        text = text.replace(",", ".")
    try:
        value = float(text)
    except ValueError as exc:
        raise ValueError(f"{label} amount must be a number, for example 12.50 or 12,50.") from exc
    if not isfinite(value) or value <= 0:
        raise ValueError(f"{label} amount must be finite and greater than 0.")
    return value


def month_start(month: str) -> date:
    try:
        return date.fromisoformat(f"{month}-01")
    except ValueError as exc:
        raise ValueError("Month must be a valid calendar month (YYYY-MM).") from exc


def current_month_key(today: date | None = None) -> str:
    return (today or date.today()).isoformat()[:7]


def current_month_label() -> str:
    return date.today().strftime("%B %Y")


def get_dashboard_snapshot(month: str | None = None) -> dict:
    from .dashboard_service import DashboardService

    summary = DashboardService().get_monthly_summary(month)
    budget = summary.pop("budget")
    return {**summary, "budget_amount": budget, "monthly_budget": budget}
