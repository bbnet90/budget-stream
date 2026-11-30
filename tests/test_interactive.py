from io import StringIO
from types import SimpleNamespace

import pytest
from rich.console import Console
from typer.testing import CliRunner

from wallet import cli, interactive
from wallet.budget_service import BudgetService
from wallet.category_service import CategoryService
from wallet.db import initialize_database
from wallet.expense_service import ExpenseService
from wallet.income_service import IncomeService
from wallet.interactive import InteractiveApp
from wallet.recurring_service import RecurringService


def _app(monkeypatch, tmp_path, keys, prompts=()):
    db_path = tmp_path / "wallet.db"
    monkeypatch.setenv("WALLET_DB_PATH", str(db_path))
    initialize_database()
    key_iter = iter(keys)
    prompt_iter = iter(prompts)
    output = StringIO()
    return (
        InteractiveApp(
            key_reader=lambda: next(key_iter, None),
            input_fn=lambda _prompt: next(prompt_iter),
            console=Console(file=output, force_terminal=False, width=100),
        ),
        output,
        db_path,
    )


def test_interactive_key_injection_supports_navigation_enter_escape_q_and_eof(monkeypatch, tmp_path):
    app, output, _ = _app(monkeypatch, tmp_path, ["down", "enter", "escape", "q"])
    app.run()
    assert "Income" in output.getvalue()
    assert "Main Menu" in output.getvalue()
    assert app.running is False

    eof_app, _, _ = _app(monkeypatch, tmp_path, [None])
    eof_app.run()
    assert eof_app.running is False


def test_read_key_restores_terminal_even_when_read_raises(monkeypatch):
    termios = pytest.importorskip("termios")
    tty = pytest.importorskip("tty")

    class BrokenInput:
        def fileno(self):
            return 7

    restored = []

    def fail_read(_fd, _size):
        raise OSError("read failed")

    monkeypatch.setattr(interactive.sys, "stdin", BrokenInput())
    monkeypatch.setattr(interactive.os, "read", fail_read)
    monkeypatch.setattr(termios, "tcgetattr", lambda _fd: ["original"])
    monkeypatch.setattr(tty, "setcbreak", lambda _fd: None)
    monkeypatch.setattr(
        termios,
        "tcsetattr",
        lambda fd, when, settings: restored.append((fd, when, settings)),
    )

    with pytest.raises(OSError, match="read failed"):
        interactive.read_key()

    assert restored == [(7, termios.TCSADRAIN, ["original"])]


def test_read_key_distinguishes_arrow_escape_sequence_from_escape(monkeypatch):
    termios = pytest.importorskip("termios")
    tty = pytest.importorskip("tty")

    class KeyInput:
        def fileno(self):
            return 7

    keys = iter([b"\x1b", b"[", b"A", b"\x1b", b"[", b"B"])
    monkeypatch.setattr(termios, "tcgetattr", lambda _fd: ["original"])
    monkeypatch.setattr(tty, "setcbreak", lambda _fd: None)
    monkeypatch.setattr(termios, "tcsetattr", lambda *_args: None)
    monkeypatch.setattr(interactive.select, "select", lambda *_args: ([True], [], []))
    monkeypatch.setattr(interactive.sys, "stdin", KeyInput())
    monkeypatch.setattr(interactive.os, "read", lambda _fd, _size: next(keys))
    assert interactive.read_key() == "up"
    assert interactive.read_key() == "down"

    monkeypatch.setattr(interactive.select, "select", lambda *_args: ([], [], []))
    monkeypatch.setattr(interactive.os, "read", lambda _fd, _size: b"\x1b")
    assert interactive.read_key() == "escape"


def test_posix_terminal_keeps_single_key_mode_between_keys_and_restores_for_input(monkeypatch):
    termios = pytest.importorskip("termios")
    tty = pytest.importorskip("tty")

    class TerminalInput:
        def fileno(self):
            return 7

    keys = iter([b"\x1b", b"[", b"A", b"\x1b", b"[", b"B"])
    raw_calls = []
    cooked_calls = []
    prompt_modes = []
    monkeypatch.setattr(interactive.sys, "stdin", TerminalInput())
    monkeypatch.setattr(termios, "tcgetattr", lambda _fd: ["original"])
    monkeypatch.setattr(tty, "setcbreak", lambda fd: raw_calls.append(fd))
    monkeypatch.setattr(termios, "tcsetattr", lambda *args: cooked_calls.append(args))
    monkeypatch.setattr(interactive.select, "select", lambda *_args: ([7], [], []))
    monkeypatch.setattr(interactive.os, "read", lambda _fd, _size: next(keys))
    terminal = interactive._PosixTerminal(
        lambda _prompt: prompt_modes.append(terminal.cbreak) or "typed"
    )

    terminal.start()
    assert terminal.read_key() == "up"
    assert terminal.read_key() == "down"
    assert len(raw_calls) == 1
    assert terminal.prompt("Value: ") == "typed"
    assert prompt_modes == [False]
    assert len(raw_calls) == 2
    terminal.close()

    assert terminal.cbreak is False
    assert len(cooked_calls) == 2


def test_posix_key_mode_keeps_terminal_output_newlines_enabled():
    pty = pytest.importorskip("pty")
    termios = pytest.importorskip("termios")
    tty = pytest.importorskip("tty")

    master_fd, slave_fd = pty.openpty()
    original_settings = termios.tcgetattr(slave_fd)
    try:
        tty.setcbreak(slave_fd)
        settings = termios.tcgetattr(slave_fd)
        assert not settings[3] & termios.ICANON
        assert not settings[3] & termios.ECHO
        assert settings[1] & termios.OPOST
    finally:
        termios.tcsetattr(slave_fd, termios.TCSADRAIN, original_settings)
        import os

        os.close(master_fd)
        os.close(slave_fd)


def test_interactive_expense_list_includes_all_history_and_opens_detail(monkeypatch, tmp_path):
    app, output, _ = _app(monkeypatch, tmp_path, ["enter", "enter", "escape", "q"])
    expenses = ExpenseService()
    expenses.add_expense(10, "Food", "old entry", "2020-01-01")
    expenses.add_expense(20, "Housing", "recent entry", "2026-01-01")

    app.run()

    rendered = output.getvalue()
    assert "Expense Detail" in rendered
    assert "2020-01-01" in rendered
    assert "old entry" in rendered


def test_interactive_validation_error_is_a_notice_and_returns_to_detail(monkeypatch, tmp_path):
    app, output, _ = _app(monkeypatch, tmp_path, ["enter", "escape"], ["0"])
    expense = ExpenseService().add_expense(25, "Food")

    app._expense_detail(expense["id"])

    assert "greater than 0" in output.getvalue()
    assert ExpenseService().repository.get_by_id(expense["id"])["amount"] == 25
    assert app.running is True


def test_interactive_expense_required_toggle_and_delete(monkeypatch, tmp_path):
    toggle_app, _, _ = _app(monkeypatch, tmp_path, ["down", "down", "down", "down", "enter"])
    expense = ExpenseService().add_expense(25, "Food")
    toggle_app._expense_detail(expense["id"])
    assert ExpenseService().repository.get_by_id(expense["id"])["is_required"] == 1

    delete_app, _, _ = _app(monkeypatch, tmp_path, ["down", "down", "down", "down", "down", "enter"])
    delete_app._expense_detail(expense["id"])
    assert ExpenseService().repository.get_by_id(expense["id"]) is None


def test_interactive_income_detail_updates_and_deletes(monkeypatch, tmp_path):
    app, _, _ = _app(monkeypatch, tmp_path, ["enter", "escape"], ["New source"])
    income = IncomeService().add_income("Salary", 100)
    app._income_detail(income["id"])
    updated = IncomeService().repository.get_by_id(income["id"])
    assert updated["source_name"] == "New source"

    delete_app, _, _ = _app(monkeypatch, tmp_path, ["down", "down", "enter"])
    delete_app._income_detail(income["id"])
    assert IncomeService().repository.get_by_id(income["id"]) is None


def test_interactive_category_and_recurring_details_update(monkeypatch, tmp_path):
    category_app, _, _ = _app(monkeypatch, tmp_path, ["enter"], ["Food market"])
    category = CategoryService().add_category("Market", "discretionary")
    category_app._category_detail(category["id"])
    assert CategoryService().repository.get_category_by_id(category["id"])["name"] == "Food market"

    recurring_app, _, _ = _app(monkeypatch, tmp_path, ["down", "down", "down", "down", "down", "enter"])
    recurring = RecurringService().add_recurring(
        type_="income",
        source_name="Salary",
        amount=100,
        next_run_date="2026-12-01",
    )
    recurring_app._recurring_detail(recurring["id"])
    assert RecurringService().get_recurring_by_id(recurring["id"])["is_active"] == 0


def test_interactive_budget_edit_and_report_escape(monkeypatch, tmp_path):
    budget_app, _, _ = _app(monkeypatch, tmp_path, ["enter", None], ["500"])
    budget_app.budget_screen()
    assert BudgetService().get_current_budget()["monthly_budget"] == 500

    report_app, output, _ = _app(monkeypatch, tmp_path, ["escape"])
    report_app.report_screen()
    assert "Net cash flow" in output.getvalue()
    assert report_app.running is True


def test_external_expense_deletion_is_noticed_after_list_refresh(monkeypatch, tmp_path):
    app, output, _ = _app(monkeypatch, tmp_path, [])
    expense = ExpenseService().add_expense(25, "Food")
    keys = iter(["enter", "enter", "escape", "q"])
    read_count = 0

    def read_key():
        nonlocal read_count
        read_count += 1
        if read_count == 2:
            ExpenseService().delete_expense(expense["id"])
        return next(keys, None)

    app.key_reader = read_key
    app.run()

    assert "deleted or is no longer available" in output.getvalue()


def test_non_tty_root_invocation_keeps_static_dashboard(monkeypatch, tmp_path):
    db_path = tmp_path / "wallet.db"
    monkeypatch.setenv("WALLET_DB_PATH", str(db_path))
    initialize_database()
    BudgetService().set_budget(100)

    result = CliRunner().invoke(cli.app, [])

    assert result.exit_code == 0
    assert "Total income" in result.output
    assert "Main Menu" not in result.output


def test_tty_root_invocation_initializes_once_and_enters_interactive(monkeypatch):
    class TTY:
        def isatty(self):
            return True

    initialized = []
    entered = []
    monkeypatch.setattr(cli.sys, "stdin", TTY())
    monkeypatch.setattr(cli.sys, "stdout", TTY())
    monkeypatch.setattr(cli, "initialize_database", lambda: initialized.append(True))
    monkeypatch.setattr("wallet.interactive.run_interactive", lambda: entered.append(True))

    cli.main(SimpleNamespace(invoked_subcommand=None))

    assert initialized == [True]
    assert entered == [True]


def test_long_list_is_windowed_to_terminal_height_and_keeps_selection_visible(monkeypatch, tmp_path):
    db_path = tmp_path / "wallet.db"
    monkeypatch.setenv("WALLET_DB_PATH", str(db_path))
    initialize_database()
    expenses = ExpenseService()
    for number in range(60):
        expenses.add_expense(1 + number, "Food", f"entry {number}", "2026-01-01")
    output = StringIO()
    keys = iter(["enter", *(["down"] * 30), "escape", "escape", "q"])
    app = InteractiveApp(
        key_reader=lambda: next(keys, None),
        input_fn=lambda _prompt: "",
        console=Console(file=output, force_terminal=False, width=100, height=14),
    )

    app.run()

    screens = output.getvalue().split("BUDGETSTREAM\n")
    expense_screens = [screen for screen in screens if screen.startswith("Expenses\n")]
    assert expense_screens
    for screen in expense_screens:
        assert len(screen.splitlines()) <= 14
    assert any("more" in screen and "❯" in screen for screen in expense_screens)


def test_selection_lost_to_external_delete_falls_back_to_first_row(monkeypatch, tmp_path):
    app, output, _ = _app(monkeypatch, tmp_path, [])
    expense = ExpenseService().add_expense(25, "Food")
    keys = iter(["enter", "enter", "escape", "q"])
    reads = 0

    def read_key():
        nonlocal reads
        reads += 1
        if reads == 2:
            ExpenseService().delete_expense(expense["id"])
        return next(keys, None)

    app.key_reader = read_key
    app.run()

    rendered = output.getvalue()
    assert "deleted or is no longer available" in rendered
    # the row after the notice is highlighted, so Enter cannot silently pick the last row
    assert "❯ + Add Expense" in rendered
