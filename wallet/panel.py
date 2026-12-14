from datetime import date
import sqlite3
import sys

from .dashboard_repository import DashboardRepository
from .dashboard_service import DashboardService
from .services import current_month_key


MISSING_TABLES = {f"no such table: {name}" for name in ("budgets", "expenses", "categories", "income")}
LIST_LIMIT = 50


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
        if str(exc) not in MISSING_TABLES:
            raise
        lines = missing
    result = {"title": "Bütçe", "lines": [s if len(s) <= 44 else s[:43] + "…" for s in lines]}
    if command := _open_command():
        result["open"] = command
    return result


def items(today: date | None = None) -> dict:
    """List provider (`command_center.lists`): this month's expenses, newest first.

    Read-only like the panel. A missing or uninitialized database gives an empty list.
    """
    repo = DashboardRepository(read_only=True)
    try:
        expenses = repo.get_recent_expenses_for_month(current_month_key(today), limit=LIST_LIMIT)
    except FileNotFoundError:
        expenses = []
    except sqlite3.OperationalError as exc:
        if str(exc) not in MISSING_TABLES:
            raise
        expenses = []
    rows = []
    for expense in expenses:
        label = " ".join(str(expense["description"] or expense["category"]).split()) or "?"
        day = f"{expense['date'][8:10]}.{expense['date'][5:7]}"
        rows.append({"text": f"{day} {label}", "value": format_amount(expense["amount"])})
    return {"rows": rows}
