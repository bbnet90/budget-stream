import sqlite3

import pytest

from wallet.category_service import CategoryService
from wallet.db import initialize_database
from wallet.expense_service import ExpenseService
from wallet.income_service import IncomeService
from wallet.recurring_service import RecurringService


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    db_path = tmp_path / "wallet.db"
    monkeypatch.setenv("WALLET_DB_PATH", str(db_path))
    initialize_database()
    return db_path


def test_expense_update_uses_id_and_preserves_required_flag(isolated_db):
    service = ExpenseService()
    expense = service.add_expense(120, "Housing")
    updated = service.update_expense(
        expense["id"],
        150,
        "Food",
        description="Lunch",
        expense_date="2026-03-04",
    )

    assert updated["id"] == expense["id"]
    assert updated["amount"] == 150
    assert updated["category_name"] == "Food"
    assert updated["description"] == "Lunch"
    assert updated["expense_date"] == "2026-03-04"
    assert updated["is_required"] == 1


def test_expense_update_validates_and_rejects_missing_id(isolated_db):
    service = ExpenseService()
    expense = service.add_expense(120, "Food")

    with pytest.raises(ValueError, match="greater than 0"):
        service.update_expense(expense["id"], 0, "Food")
    with pytest.raises(ValueError, match="does not exist"):
        service.update_expense(999, 100, "Food")

    assert service.repository.get_by_id(expense["id"])["amount"] == 120
    assert service.repository.update_by_id(999, 1, 100, None, "2026-01-01", 0) is None


def test_income_update_delete_and_validation(isolated_db):
    service = IncomeService()
    income = service.add_income("Salary", 3000)
    updated = service.update_income(income["id"], "New salary", 4000)

    assert updated["source_name"] == "New salary"
    assert updated["amount"] == 4000
    assert updated["month"] == income["month"]

    with pytest.raises(ValueError, match="required"):
        service.update_income(income["id"], "  ", 4000)
    with pytest.raises(ValueError, match="does not exist"):
        service.update_income(999, "Other", 100)

    assert service.delete_income(income["id"]) is True
    assert service.repository.get_by_id(income["id"]) is None
    assert service.repository.delete_by_id(999) is False
    with pytest.raises(ValueError, match="does not exist"):
        service.delete_income(999)


def test_category_update_is_id_based_and_does_not_rewrite_expense_history(isolated_db):
    categories = CategoryService()
    expenses = ExpenseService()
    category = categories.get_category("Housing")
    expense = expenses.add_expense(500, "Housing")

    updated = categories.update_category(category["id"], "Home", "discretionary")

    assert updated["id"] == category["id"]
    assert updated["name"] == "Home"
    assert updated["kind"] == "discretionary"
    assert expenses.repository.get_by_id(expense["id"])["is_required"] == 1


def test_category_update_validation_missing_and_default_rules(isolated_db):
    service = CategoryService()
    default = service.get_category("Food")
    assert default is not None

    with pytest.raises(ValueError, match="already exists"):
        service.update_category(default["id"], "Housing", "required")
    with pytest.raises(ValueError, match="required or discretionary"):
        service.update_category(default["id"], "Food", "optional")
    with pytest.raises(ValueError, match="does not exist"):
        service.update_category(999, "Missing", "required")
    with pytest.raises(ValueError, match="default category"):
        service.delete_category("Food")

    renamed = service.update_category(default["id"], "Meals", "required")
    initialize_database()
    assert service.repository.get_category_by_id(default["id"])["name"] == "Meals"
    assert service.get_category("Food") is None
    assert renamed["is_default"] is True


def test_category_repository_returns_none_for_missing_update(isolated_db):
    assert CategoryService().repository.update_by_id(999, "Unknown", "required") is None


def test_recurring_update_and_missing_id(isolated_db):
    service = RecurringService()
    recurring = service.add_recurring(
        type_="income",
        source_name="Salary",
        amount=3000,
        next_run_date="2026-03-01",
    )

    updated = service.update_recurring(
        recurring["id"],
        type_="income",
        source_name="New salary",
        category_name=None,
        amount=3500,
        description=None,
        next_run_date="2026-04-01",
    )
    assert updated["id"] == recurring["id"]
    assert updated["source_name"] == "New salary"
    assert updated["amount"] == 3500
    assert updated["next_run_date"] == "2026-04-01"

    with pytest.raises(ValueError, match="greater than 0"):
        service.update_recurring(
            recurring["id"],
            type_="income",
            source_name="Salary",
            category_name=None,
            amount=0,
            description=None,
            next_run_date="2026-04-01",
        )
    with pytest.raises(ValueError, match="does not exist"):
        service.update_recurring(
            999,
            type_="income",
            source_name="Salary",
            category_name=None,
            amount=10,
            description=None,
            next_run_date="2026-04-01",
        )

    assert service.repository.update_by_id(
        999, "income", "Other", None, 10, None, "monthly", "2026-04-01"
    ) is None
    assert service.delete_recurring(recurring["id"]) is None
    assert service.repository.delete_by_id(recurring["id"]) is False


def test_recurring_update_requires_valid_type_category_and_date(isolated_db):
    service = RecurringService()
    recurring = service.add_recurring(
        type_="expense",
        category_name="Food",
        amount=50,
        next_run_date="2026-03-01",
    )
    original_id = recurring["id"]

    for fields, message in (
        ({"type_": "other", "category_name": None}, "income or expense"),
        ({"type_": "expense", "category_name": "Missing"}, "does not exist"),
        ({"type_": "expense", "category_name": "Food", "next_run_date": "bad-date"}, "valid ISO date"),
    ):
        args = {
            "type_": "expense",
            "source_name": None,
            "category_name": "Food",
            "amount": 50,
            "description": None,
            "next_run_date": "2026-03-01",
        }
        args.update(fields)
        with pytest.raises(ValueError, match=message):
            service.update_recurring(original_id, **args)


def test_income_and_expense_all_history_listings(isolated_db):
    expenses = ExpenseService()
    income = IncomeService()
    expenses.add_expense(10, "Food", expense_date="2020-01-01")
    income.add_income("Old income", 20, month="2020-01")

    assert len(expenses.list_expenses()) == 1
    assert expenses.list_current_month_expenses() == []
    assert len(income.list_income()) == 1
    assert income.list_current_month_income() == []


def test_category_kind_update_leaves_existing_is_required_value(isolated_db):
    categories = CategoryService()
    expenses = ExpenseService()
    category = categories.get_category("Food")
    expense = expenses.add_expense(20, "Food")
    categories.update_category(category["id"], "Food", "required")

    with sqlite3.connect(isolated_db) as connection:
        is_required = connection.execute(
            "SELECT is_required FROM expenses WHERE id = ?", (expense["id"],)
        ).fetchone()[0]
    assert is_required == 0
