from datetime import date
import sqlite3
import sys

from .dashboard_repository import DashboardRepository
from .dashboard_service import DashboardService


def format_amount(value: float) -> str:
    return f"{value:,.2f}".translate(str.maketrans(",.", ".,"))


def _open_command() -> list[str]:
    """Open the interactive mode with this interpreter, so no PATH entry is needed."""
    return [sys.executable, "-m", "wallet"] if sys.executable else []


def panel(today: date | None = None) -> dict:
    repo = DashboardRepository(read_only=True)
    missing = ["Henüz veri yok.", "Başlamak için:", "wallet budget set --amount <tutar>"]
    try:
        summary = DashboardService(repo).get_monthly_summary(today=today)
        month = summary["month"]
        spent = format_amount(summary["total_expenses"])
        if summary["budget_configured"]:
            currency = repo.get_currency_for_month(month)
            lines = [
                f"{month} · Bütçe {format_amount(summary['budget'])} {currency}",
                f"Harcanan {spent} (%{summary['budget_usage_percentage']:.0f})",
                f"Kalan {format_amount(summary['remaining_budget'])}",
                f"Günlük kullanılabilir: {format_amount(summary['daily_available'])} ({summary['days_remaining']} gün)",
            ]
        else:
            lines = [month, "Bu ay için bütçe belirlenmemiş.", "Belirlemek için:",
                     "wallet budget set --amount <tutar>"]
            if summary["expense_count"]:
                lines.append(f"Harcanan {spent}")
    except FileNotFoundError:
        lines = missing
    except sqlite3.OperationalError as exc:
        if str(exc) not in {f"no such table: {name}" for name in ("budgets", "expenses", "categories", "income")}:
            raise
        lines = missing
    result = {"title": "Bütçe", "lines": [s if len(s) <= 44 else s[:43] + "…" for s in lines]}
    if command := _open_command():
        result["open"] = command
    return result
