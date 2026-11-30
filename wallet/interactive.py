from __future__ import annotations

import os
import select
import sqlite3
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from enum import Enum
from functools import partial
from typing import Any, Generic, Protocol, TypeVar, cast

from rich.console import Console
from rich.text import Text

from .budget_service import BudgetService
from .category_service import CategoryService
from .dashboard_service import DashboardService
from .expense_service import ExpenseService
from .income_service import IncomeService
from .recurring_service import RecurringService
from .report_service import ReportService
from .services import current_month_label

T = TypeVar("T")


class _Control(Enum):
    BACK = "back"
    QUIT = "quit"


_BACK = _Control.BACK
_QUIT = _Control.QUIT
_ESCAPE_SEQUENCE_TIMEOUT = 0.1


class _WindowsConsole(Protocol):
    def getwch(self) -> str: ...


@dataclass(frozen=True)
class Choice(Generic[T]):
    key: object
    label: str
    value: T


def read_key() -> str | None:
    """Read one key while restoring the terminal's original settings."""
    if os.name == "nt":
        import msvcrt

        getwch = cast(_WindowsConsole, msvcrt).getwch
        key = getwch()
        if key in ("\x00", "\xe0"):
            key = getwch()
            return {"H": "up", "P": "down"}.get(key, key)
        if key == "\x1b":
            return "escape"
        if key in ("\r", "\n"):
            return "enter"
        if key in ("\x03", "\x04"):
            return None
        return key.lower()

    import termios
    import tty

    descriptor = sys.stdin.fileno()
    previous_settings = termios.tcgetattr(descriptor)
    try:
        tty.setcbreak(descriptor)
        return _read_posix_key(descriptor)
    finally:
        termios.tcsetattr(descriptor, termios.TCSADRAIN, previous_settings)


def _read_posix_key(descriptor: int) -> str | None:
    byte_key = os.read(descriptor, 1)
    if not byte_key:
        return None
    if byte_key == b"\x04":
        return None
    if byte_key in (b"\r", b"\n"):
        return "enter"
    if byte_key != b"\x1b":
        if byte_key == b"\x03":
            return None
        return byte_key.decode("utf-8", errors="ignore").lower()

    if not select.select([descriptor], [], [], _ESCAPE_SEQUENCE_TIMEOUT)[0]:
        return "escape"
    prefix = os.read(descriptor, 1)
    if prefix not in (b"[", b"O"):
        return "escape"
    if not select.select([descriptor], [], [], _ESCAPE_SEQUENCE_TIMEOUT)[0]:
        return "escape"
    suffix = os.read(descriptor, 1)
    return {b"A": "up", b"B": "down"}.get(suffix, "escape")


class _PosixTerminal:
    def __init__(self, input_fn: Callable[[str], str]):
        import termios
        import tty

        self.termios = termios
        self.tty = tty
        self.descriptor = sys.stdin.fileno()
        self.input_fn = input_fn
        self.original_settings: list[Any] | None = None
        self.cbreak = False

    def start(self) -> None:
        self.original_settings = self.termios.tcgetattr(self.descriptor)
        self._set_cbreak()

    def read_key(self) -> str | None:
        return _read_posix_key(self.descriptor)

    def prompt(self, message: str) -> str:
        was_cbreak = self.cbreak
        self._restore_cooked()
        try:
            return self.input_fn(message)
        finally:
            if was_cbreak:
                self._set_cbreak()

    def close(self) -> None:
        self._restore_cooked()

    def _set_cbreak(self) -> None:
        self.tty.setcbreak(self.descriptor)
        self.cbreak = True

    def _restore_cooked(self) -> None:
        if self.original_settings is not None:
            self.termios.tcsetattr(
                self.descriptor,
                self.termios.TCSADRAIN,
                self.original_settings,
            )
        self.cbreak = False


class InteractiveApp:
    def __init__(
        self,
        *,
        key_reader: Callable[[], str | None] | None = None,
        input_fn: Callable[[str], str] | None = None,
        console: Console | None = None,
    ):
        self.key_reader = key_reader or read_key
        self.input_fn = input_fn or input
        self.console = console or Console(markup=False, emoji=False)
        self.notice: str | None = None
        self.running = True
        self.expenses = ExpenseService()
        self.income = IncomeService()
        self.categories = CategoryService()
        self.budgets = BudgetService()
        self.recurring = RecurringService()
        self.dashboard = DashboardService()
        self.reports = ReportService()

    def run(self) -> None:
        choices = [
            Choice("expenses", "Expenses", "expenses"),
            Choice("income", "Income", "income"),
            Choice("categories", "Categories", "categories"),
            Choice("budget", "Budget", "budget"),
            Choice("recurring", "Recurring", "recurring"),
            Choice("report", "Report", "report"),
            Choice("quit", "Quit", "quit"),
        ]
        selected_key = None
        while self.running:
            selected = self._list_screen(
                "Main Menu",
                lambda: choices,
                summary_lines=self._dashboard_lines,
                selected_key=selected_key,
            )
            if selected is _QUIT:
                self.running = False
                return
            if selected is None:
                return
            if selected is _BACK:
                continue
            if not isinstance(selected, Choice):
                return
            selected_key = selected.key
            if selected.value == "quit":
                self.running = False
                return
            {
                "expenses": self.expenses_screen,
                "income": self.income_screen,
                "categories": self.categories_screen,
                "budget": self.budget_screen,
                "recurring": self.recurring_screen,
                "report": self.report_screen,
            }[selected.value]()

    def expenses_screen(self) -> None:
        selected_key = None
        while self.running:
            selected = self._list_screen(
                "Expenses",
                lambda: [
                    *(
                        Choice(
                            ("expense", item["id"]),
                            self._expense_label(item),
                            ("expense", item["id"]),
                        )
                        for item in self.expenses.list_expenses()
                    ),
                    Choice("add", "+ Add Expense", "add"),
                    Choice("back", "Back", "back"),
                ],
                selected_key=selected_key,
            )
            if selected is _QUIT or selected is None:
                self.running = False
                return
            if selected is _BACK or selected.value == "back":
                return
            if not isinstance(selected, Choice):
                return
            selected_key = selected.key
            if selected.value == "add":
                self._add_expense()
            else:
                self._expense_detail(selected.value[1])

    def income_screen(self) -> None:
        selected_key = None
        while self.running:
            selected = self._list_screen(
                "Income",
                lambda: [
                    *(
                        Choice(
                            ("income", item["id"]),
                            f'{item["source_name"]}  |  {item["amount"]:,.2f}  |  {item["month"]}',
                            ("income", item["id"]),
                        )
                        for item in self.income.list_income()
                    ),
                    Choice("add", "+ Add Income", "add"),
                    Choice("back", "Back", "back"),
                ],
                selected_key=selected_key,
            )
            if selected is _QUIT or selected is None:
                self.running = False
                return
            if selected is _BACK or selected.value == "back":
                return
            if not isinstance(selected, Choice):
                return
            selected_key = selected.key
            if selected.value == "add":
                self._add_income()
            else:
                self._income_detail(selected.value[1])

    def categories_screen(self) -> None:
        selected_key = None
        while self.running:
            selected = self._list_screen(
                "Categories",
                lambda: [
                    *(
                        Choice(
                            ("category", item["id"]),
                            f'{item["name"]}  |  {item["kind"]}{"  |  default" if item["is_default"] else ""}',
                            ("category", item["id"]),
                        )
                        for item in self.categories.list_categories()
                    ),
                    Choice("add", "+ Add Category", "add"),
                    Choice("back", "Back", "back"),
                ],
                selected_key=selected_key,
            )
            if selected is _QUIT or selected is None:
                self.running = False
                return
            if selected is _BACK or selected.value == "back":
                return
            if not isinstance(selected, Choice):
                return
            selected_key = selected.key
            if selected.value == "add":
                self._add_category()
            else:
                self._category_detail(selected.value[1])

    def budget_screen(self) -> None:
        while self.running:
            selected = self._list_screen(
                "Budget",
                lambda: self._budget_choices(),
                summary_lines=[current_month_label()],
            )
            if selected is _QUIT or selected is None:
                self.running = False
                return
            if selected is _BACK or selected.value == "back":
                return
            if not isinstance(selected, Choice):
                return
            value = self._prompt("Monthly budget amount: ")
            if value is None:
                return
            self._perform(partial(self.budgets.set_budget, value), "Budget updated.")

    def recurring_screen(self) -> None:
        selected_key = None
        while self.running:
            selected = self._list_screen(
                "Recurring",
                lambda: [
                    *(
                        Choice(
                            ("recurring", item["id"]),
                            self._recurring_label(item),
                            ("recurring", item["id"]),
                        )
                        for item in self.recurring.list_recurring()
                    ),
                    Choice("add", "+ Add Recurring", "add"),
                    Choice("apply", "Apply due", "apply"),
                    Choice("back", "Back", "back"),
                ],
                selected_key=selected_key,
            )
            if selected is _QUIT or selected is None:
                self.running = False
                return
            if selected is _BACK or selected.value == "back":
                return
            if not isinstance(selected, Choice):
                return
            selected_key = selected.key
            if selected.value == "add":
                self._add_recurring()
            elif selected.value == "apply":
                self._perform(
                    lambda: self.recurring.apply_due_recurring(),
                    "Applied due recurring transactions.",
                )
            else:
                self._recurring_detail(selected.value[1])

    def report_screen(self) -> None:
        report = self.reports.get_current_report()
        lines = [
            f"Income: {report['income_vs_expense']['total_income']:,.2f}",
            f"Expenses: {report['income_vs_expense']['total_expenses']:,.2f}",
            f"Net cash flow: {report['income_vs_expense']['net_cash_flow']:,.2f}",
            f"Expense-to-income: {report['income_vs_expense']['expense_to_income_percentage']:.2f}%",
            f"Required expenses: {report['expense_breakdown']['required_expenses']:,.2f}",
            f"Discretionary expenses: {report['expense_breakdown']['discretionary_expenses']:,.2f}",
            f"Monthly budget: {report['budget_comparison']['monthly_budget']:,.2f}",
            f"Remaining budget: {report['budget_comparison']['remaining_budget']:,.2f}",
            "Category spending:",
        ]
        lines.extend(
            f"  {item['category']}: {item['amount']:,.2f} ({item['percentage_of_total_expenses']:.2f}%)"
            for item in report["category_spending"]
        )
        self._read_only_screen("Report", lines)

    def _dashboard_lines(self) -> list[str]:
        summary = self.dashboard.get_monthly_summary()
        return [
            summary["month_label"],
            f"Income: {summary['total_income']:,.2f}",
            f"Budget: {summary['budget']:,.2f}",
            f"Expenses: {summary['total_expenses']:,.2f}",
            f"Expense count: {summary['expense_count']}",
            f"Budget usage: {summary['budget_usage_percentage']:.1f}%",
            f"Remaining: {summary['remaining_budget']:,.2f}",
            f"Days remaining: {summary['days_remaining']}",
            f"Daily available: {summary['daily_available']:,.2f}",
            f"Required: {summary['required_expenses']:,.2f}",
            f"Discretionary: {summary['discretionary_expenses']:,.2f}",
        ]

    def _budget_choices(self) -> list[Choice[Any]]:
        budget = self.budgets.get_current_budget()
        amount = "Not set" if budget is None else f'{budget["monthly_budget"]:,.2f}'
        return [
            Choice("amount", f"Monthly Budget: {amount}", "amount"),
            Choice("back", "Back", "back"),
        ]

    def _list_screen(
        self,
        title: str,
        load_choices: Callable[[], list[Choice[Any]]],
        *,
        summary_lines: list[str] | Callable[[], list[str]] | None = None,
        selected_key: object | None = None,
    ) -> Choice[Any] | _Control | None:
        while self.running:
            choices = load_choices()
            summary = summary_lines() if callable(summary_lines) else summary_lines or []
            if selected_key is not None:
                index = next((i for i, choice in enumerate(choices) if choice.key == selected_key), -1)
                if index < 0:
                    self._notify("The selected record was deleted or is no longer available.")
                    selected_key = None
                    index = 0
            else:
                index = 0
            self._draw(title, [*summary, *(choice.label for choice in choices)], index, summary_count=len(summary))
            if not choices:
                return _BACK
            key = self.key_reader()
            if key is None:
                self.running = False
                return None
            if key in ("q", "Q"):
                self.running = False
                return _QUIT
            if key == "escape":
                return _BACK
            if key == "up":
                index = (index - 1) % len(choices)
                selected_key = choices[index].key
            elif key == "down":
                index = (index + 1) % len(choices)
                selected_key = choices[index].key
            elif key == "enter":
                return choices[index]
        return None

    def _detail_screen(
        self,
        title: str,
        load_record: Callable[[], dict[str, Any] | None],
        choices_for: Callable[[dict[str, Any]], list[Choice[Any]]],
        handle: Callable[[dict[str, Any], Choice[Any]], None],
        record_description: str,
    ) -> None:
        selected_key: object | None = None
        while self.running:
            record = load_record()
            if record is None:
                self._notify(f"{record_description} was deleted or is no longer available.")
                return

            def load_choices() -> list[Choice[Any]]:
                current = load_record()
                if current is None:
                    self._notify(f"{record_description} was deleted or is no longer available.")
                    return []
                return choices_for(current)

            selected = self._list_screen(
                title,
                load_choices,
                selected_key=selected_key,
            )
            if selected is _QUIT or selected is None:
                self.running = False
                return
            if selected is _BACK or selected.value == "back":
                return
            if not isinstance(selected, Choice):
                return
            latest = load_record()
            if latest is None:
                self._notify(f"{record_description} was deleted or is no longer available.")
                return
            selected_key = selected.key
            handle(latest, selected)

    def _expense_detail(self, expense_id: int) -> None:
        def choices(expense: dict[str, Any]) -> list[Choice[Any]]:
            return [
                Choice("amount", f'Amount: {expense["amount"]:,.2f}', "amount"),
                Choice("category", f'Category: {expense["category_name"]}', "category"),
                Choice("description", f'Description: {expense["description"] or "-"}', "description"),
                Choice("date", f'Date: {expense["expense_date"]}', "date"),
                Choice("required", f'Required: {"Yes" if expense["is_required"] else "No"}', "required"),
                Choice("delete", "Delete", "delete"),
                Choice("back", "Back", "back"),
            ]

        def handle(expense: dict[str, Any], choice: Choice[Any]) -> None:
            if choice.value == "back":
                return
            if choice.value == "delete":
                self._perform(lambda: self.expenses.delete_expense(expense_id), "Expense deleted.")
                return
            if choice.value == "required":
                self._update_expense(expense, is_required=not bool(expense["is_required"]))
                return
            if choice.value == "category":
                category = self._choose_category()
                if not isinstance(category, dict):
                    return
                self._update_expense(expense, category_name=category["name"])
                return
            prompts = {"amount": "Amount: ", "description": "Description: ", "date": "Date (YYYY-MM-DD): "}
            value = self._prompt(prompts[choice.value])
            if value is None:
                return
            if choice.value == "amount":
                self._update_expense(expense, amount=value)
            elif choice.value == "description":
                self._update_expense(expense, description=value or None)
            else:
                self._update_expense(expense, expense_date=value)

        self._detail_screen(
            "Expense Detail",
            lambda: self.expenses.repository.get_by_id(expense_id),
            choices,
            handle,
            f"Expense #{expense_id}",
        )

    def _update_expense(self, expense: dict[str, Any], **updates: Any) -> None:
        values = {
            "amount": expense["amount"],
            "category_name": expense["category_name"],
            "description": expense["description"],
            "expense_date": expense["expense_date"],
            "is_required": bool(expense["is_required"]),
            **updates,
        }
        self._perform(
            lambda: self.expenses.update_expense(expense["id"], **values),
            "Expense updated.",
        )

    def _income_detail(self, income_id: int) -> None:
        def choices(income: dict[str, Any]) -> list[Choice[Any]]:
            return [
                Choice("source", f'Source: {income["source_name"]}', "source"),
                Choice("amount", f'Amount: {income["amount"]:,.2f}', "amount"),
                Choice("delete", "Delete", "delete"),
                Choice("back", "Back", "back"),
            ]

        def handle(income: dict[str, Any], choice: Choice[Any]) -> None:
            if choice.value == "back":
                return
            if choice.value == "delete":
                self._perform(lambda: self.income.delete_income(income_id), "Income deleted.")
                return
            prompt = "Source: " if choice.value == "source" else "Amount: "
            value = self._prompt(prompt)
            if value is None:
                return
            source = value if choice.value == "source" else income["source_name"]
            amount = value if choice.value == "amount" else income["amount"]
            self._perform(lambda: self.income.update_income(income_id, source, amount), "Income updated.")

        self._detail_screen(
            "Income Detail",
            lambda: self.income.repository.get_by_id(income_id),
            choices,
            handle,
            f"Income #{income_id}",
        )

    def _category_detail(self, category_id: int) -> None:
        def choices(category: dict[str, Any]) -> list[Choice[Any]]:
            return [
                Choice("name", f'Name: {category["name"]}', "name"),
                Choice("kind", f'Kind: {category["kind"]}', "kind"),
                Choice("delete", "Delete", "delete"),
                Choice("back", "Back", "back"),
            ]

        def handle(category: dict[str, Any], choice: Choice[Any]) -> None:
            if choice.value == "back":
                return
            if choice.value == "delete":
                self._perform(lambda: self.categories.delete_category(category["name"]), "Category deleted.")
                return
            if choice.value == "kind":
                kind = self._choose_kind()
                if not isinstance(kind, str):
                    return
                name = category["name"]
            else:
                name = self._prompt("Category name: ")
                if name is None:
                    return
                kind = category["kind"]
            self._perform(
                lambda: self.categories.update_category(category_id, name, kind),
                "Category updated.",
            )

        self._detail_screen(
            "Category Detail",
            lambda: self.categories.repository.get_category_by_id(category_id),
            choices,
            handle,
            f"Category #{category_id}",
        )

    def _recurring_detail(self, recurring_id: int) -> None:
        def choices(entry: dict[str, Any]) -> list[Choice[Any]]:
            name = entry["source_name"] or entry["category_name"] or "-"
            return [
                Choice("type", f'Type: {entry["type"]}', "type"),
                Choice("name", f'Source/Category: {name}', "name"),
                Choice("amount", f'Amount: {entry["amount"]:,.2f}', "amount"),
                Choice("description", f'Description: {entry["description"] or "-"}', "description"),
                Choice("next_run", f'Next Run: {entry["next_run_date"]}', "next_run"),
                Choice("status", f'Status: {"Active" if entry["is_active"] else "Inactive"}', "status"),
                Choice("delete", "Delete", "delete"),
                Choice("back", "Back", "back"),
            ]

        def handle(entry: dict[str, Any], choice: Choice[Any]) -> None:
            if choice.value == "back":
                return
            if choice.value == "delete":
                self._perform(lambda: self.recurring.delete_recurring(recurring_id), "Recurring entry deleted.")
                return
            if choice.value == "status":
                operation = (
                    self.recurring.disable_recurring
                    if entry["is_active"]
                    else self.recurring.enable_recurring
                )
                self._perform(
                    lambda: operation(recurring_id),
                    "Recurring status updated.",
                )
                return

            type_ = entry["type"]
            source = entry["source_name"]
            category = entry["category_name"]
            amount = entry["amount"]
            description = entry["description"]
            next_run = entry["next_run_date"]
            if choice.value == "type":
                selected_type = self._choose_recurring_type(type_)
                if not isinstance(selected_type, str):
                    return
                type_ = selected_type
                if type_ == "income" and entry["type"] != "income":
                    source = self._prompt("Source: ")
                    if source is None:
                        return
                    category = None
                elif type_ == "expense" and entry["type"] != "expense":
                    selected_category = self._choose_category()
                    if not isinstance(selected_category, dict):
                        return
                    category = selected_category["name"]
                    source = None
                else:
                    source = entry["source_name"]
                    category = entry["category_name"]
            elif choice.value == "name":
                value = self._prompt("Source name: " if type_ == "income" else "Category name: ")
                if value is None:
                    return
                source = value if type_ == "income" else None
                category = value if type_ == "expense" else None
            else:
                value = self._prompt(
                    {
                        "amount": "Amount: ",
                        "description": "Description: ",
                        "next_run": "Next run date (YYYY-MM-DD): ",
                    }[choice.value]
                )
                if value is None:
                    return
                if choice.value == "amount":
                    amount = value
                elif choice.value == "description":
                    description = value or None
                else:
                    next_run = value
            self._update_recurring(
                entry,
                type_=type_,
                source_name=source,
                category_name=category,
                amount=amount,
                description=description,
                next_run_date=next_run,
            )

        self._detail_screen(
            "Recurring Detail",
            lambda: self.recurring.get_recurring_by_id(recurring_id),
            choices,
            handle,
            f"Recurring transaction #{recurring_id}",
        )

    def _update_recurring(self, entry: dict[str, Any], **updates: Any) -> None:
        values = {
            "type_": entry["type"],
            "amount": entry["amount"],
            "next_run_date": entry["next_run_date"],
            "source_name": entry["source_name"],
            "category_name": entry["category_name"],
            "description": entry["description"],
            **updates,
        }
        self._perform(
            lambda: self.recurring.update_recurring(entry["id"], **values),
            "Recurring entry updated.",
        )

    def _add_expense(self) -> None:
        amount = self._prompt("Amount: ")
        if amount is None:
            return
        category = self._choose_category()
        if not isinstance(category, dict):
            return
        description = self._prompt("Description (optional): ")
        if description is None:
            return
        expense_date = self._prompt(f"Date (YYYY-MM-DD, default {date.today().isoformat()}): ")
        if expense_date is None:
            return
        self._perform(
            lambda: self.expenses.add_expense(
                amount,
                category["name"],
                description=description or None,
                expense_date=expense_date or date.today().isoformat(),
            ),
            "Expense added.",
        )

    def _add_income(self) -> None:
        source = self._prompt("Source: ")
        if source is None:
            return
        amount = self._prompt("Amount: ")
        if amount is None:
            return
        self._perform(lambda: self.income.add_income(source, amount), "Income added.")

    def _add_category(self) -> None:
        name = self._prompt("Category name: ")
        if name is None:
            return
        kind = self._choose_kind()
        if not isinstance(kind, str):
            return
        self._perform(lambda: self.categories.add_category(name, kind), "Category added.")

    def _add_recurring(self) -> None:
        type_ = self._choose_recurring_type()
        if not isinstance(type_, str):
            return
        source = None
        category = None
        if type_ == "income":
            source = self._prompt("Source: ")
            if source is None:
                return
        else:
            selected_category = self._choose_category()
            if not isinstance(selected_category, dict):
                return
            category = selected_category["name"]
        amount = self._prompt("Amount: ")
        if amount is None:
            return
        description = self._prompt("Description (optional): ")
        if description is None:
            return
        next_run = self._prompt("Next run date (YYYY-MM-DD): ")
        if next_run is None:
            return
        self._perform(
            lambda: self.recurring.add_recurring(
                type_,
                amount,
                next_run_date=next_run,
                source_name=source,
                category_name=category,
                description=description or None,
            ),
            "Recurring entry added.",
        )

    def _choose_category(self) -> dict[str, Any] | _Control | None:
        selected = self._list_screen(
            "Choose Category",
            lambda: [
                *(
                    Choice(("category", category["id"]), category["name"], category)
                    for category in self.categories.list_categories()
                ),
                Choice("back", "Back", "back"),
            ],
        )
        if selected is _QUIT or selected is _BACK or selected is None:
            return selected
        return selected.value if selected.value != "back" else _BACK

    def _choose_kind(self) -> str | _Control | None:
        selected = self._list_screen(
            "Choose Category Kind",
            lambda: [
                Choice("required", "required", "required"),
                Choice("discretionary", "discretionary", "discretionary"),
                Choice("back", "Back", "back"),
            ],
        )
        if selected is _QUIT or selected is _BACK or selected is None:
            return selected
        return selected.value if selected.value != "back" else _BACK

    def _choose_recurring_type(self, current_type: str | None = None) -> str | _Control | None:
        selected = self._list_screen(
            "Choose Recurring Type",
            lambda: [
                Choice("income", "income", "income"),
                Choice("expense", "expense", "expense"),
                Choice("back", "Back", "back"),
            ],
            selected_key=current_type,
        )
        if selected is _QUIT or selected is _BACK or selected is None:
            return selected
        return selected.value if selected.value != "back" else _BACK

    def _read_only_screen(self, title: str, lines: list[str]) -> None:
        while self.running:
            self._draw(title, lines, -1, selectable=False)
            key = self.key_reader()
            if key is None:
                self.running = False
                return
            if key in ("q", "Q"):
                self.running = False
                return
            if key == "escape":
                return

    def _draw(
        self,
        title: str,
        lines: list[str],
        selected_index: int,
        *,
        summary_count: int = 0,
        selectable: bool = True,
    ) -> None:
        self.console.clear()
        self.console.print(Text("BUDGETSTREAM", style="bold green"))
        self.console.print(Text(title, style="bold cyan"))
        self.console.print(Text("─" * max(24, min(72, len(title) + 24)), style="dim"))
        if selectable:
            summary = lines[:summary_count]
            rows = lines[summary_count:]
            for line in summary:
                self.console.print(line)
            capacity = max(3, self.console.size.height - 5 - len(summary) - (1 if self.notice else 0))
            start, end = 0, len(rows)
            if len(rows) > capacity:
                capacity = max(1, capacity - 2)
                anchor = max(selected_index, 0)
                start = min(max(anchor - capacity // 2, 0), len(rows) - capacity)
                end = start + capacity
                self.console.print(Text(f"  ↑ {start} more" if start else "", style="dim"))
            for row_index in range(start, end):
                marker = "❯ " if row_index == selected_index else "  "
                style = "bold yellow" if row_index == selected_index else ""
                self.console.print(Text(marker + rows[row_index], style=style))
            if end < len(rows):
                self.console.print(Text(f"  ↓ {len(rows) - end} more", style="dim"))
        else:
            for line in lines:
                self.console.print(line)
        if self.notice:
            self.console.print(Text(f"Notice: {self.notice}", style="yellow"))
            self.notice = None
        hint = "↑/↓ Move  Enter Select  Esc Back  q Quit" if selectable else "Esc Back  q Quit"
        self.console.print(Text(hint, style="dim"))

    def _prompt(self, message: str) -> str | None:
        try:
            return self.input_fn(message)
        except EOFError:
            self.running = False
            return None

    def _perform(self, operation: Callable[[], Any], success_message: str) -> None:
        try:
            operation()
            self._notify(success_message)
        except (ValueError, sqlite3.Error, OSError) as exc:
            self._notify(str(exc))

    def _notify(self, message: str) -> None:
        self.notice = message

    @staticmethod
    def _expense_label(expense: dict[str, Any]) -> str:
        description = f'  |  {expense["description"]}' if expense["description"] else ""
        return (
            f'#{expense["id"]}  {expense["expense_date"]}  '
            f'{expense["category_name"]}  {expense["amount"]:,.2f}{description}'
        )

    @staticmethod
    def _recurring_label(entry: dict[str, Any]) -> str:
        name = entry["source_name"] or entry["category_name"] or "-"
        status = "Active" if entry["is_active"] else "Inactive"
        return (
            f'#{entry["id"]}  {entry["type"]}  {name}  {entry["amount"]:,.2f}  '
            f'{entry["next_run_date"]}  {status}'
        )


def run_interactive(
    *,
    key_reader: Callable[[], str | None] | None = None,
    input_fn: Callable[[str], str] | None = None,
    console: Console | None = None,
) -> None:
    if key_reader is not None or os.name == "nt":
        InteractiveApp(key_reader=key_reader, input_fn=input_fn, console=console).run()
        return

    terminal = _PosixTerminal(input_fn or input)
    try:
        terminal.start()
        InteractiveApp(
            key_reader=terminal.read_key,
            input_fn=terminal.prompt,
            console=console,
        ).run()
    finally:
        terminal.close()
