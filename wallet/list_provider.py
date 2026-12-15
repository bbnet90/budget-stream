from __future__ import annotations

from .config import get_db_path
from .expense_service import ExpenseService
from .dashboard_service import DashboardService


def list_expenses() -> dict:
    db_path = get_db_path()
    expense_svc = ExpenseService()
    dashboard_svc = DashboardService()

    # Bu ay harcamaları (yeniden eskiye)
    expenses = expense_svc.list_current_month_expenses()

    # Aylık özet
    summary = dashboard_svc.get_monthly_summary()
    budget = summary.get("budget", 0)
    remaining = summary.get("remaining_budget", 0)
    total_expenses = summary.get("total_expenses", 0)

    rows = []

    # İlk satır: bütçe özeti
    rows.append({
        "text": f"Bütçe: {budget:.2f} ₺  |  Harcama: {total_expenses:.2f} ₺  |  Kalan: {remaining:.2f} ₺",
        "value": ""
    })
    rows.append({"text": "─" * 44, "value": ""})

    # Harcamalar (en fazla 18 satır - panel için)
    for e in expenses[:18]:
        cat = e.get("category_name", "Genel")
        date_str = e.get("expense_date", "")
        # Format: 2026-12-15 -> 15.12
        if len(date_str) == 10:
            date_str = f"{date_str[8:10]}.{date_str[5:7]}"
        rows.append({
            "text": f"{date_str}  {cat}",
            "value": f"{e['amount']:.2f} ₺"
        })

    return {"rows": rows}