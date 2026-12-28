# Changelog

## Unreleased

- Installing on Android (Termux) no longer fails on `pydantic-core`: typer is kept below 0.29, the first version that needs pydantic.
- Fixed monthly recurring entries on day 29, 30, or 31 moving to an earlier day for good after a short month. The chosen day is now stored, and existing databases are upgraded on the next run.
- Amounts can be written with a decimal comma, such as `12,50`. Text that is not a number gets a clear error.
- Added a keyboard-driven interactive mode with record editing, opened by running `wallet` in a terminal.
- Added `python -m wallet` so the interactive mode runs without `wallet` on PATH.
- Added a read-only monthly budget panel for command-center (`budget` entry point). Enter on the panel opens the interactive mode.
- Added a read-only expense list for command-center (`command_center.lists`, `budget` entry point): this month's expenses, newest first, amount on the right.
- Added tests for the interactive mode and the panel.
- Added a GitHub Actions workflow that runs the test suite on every push and pull request.

## 0.1.0

- Set a monthly budget and track income and expenses in a local SQLite ledger.
- Classify spending as required or discretionary with built-in and custom categories.
- View remaining budget, daily available spending, cash flow, and category breakdowns.
- Define monthly recurring income and expenses and apply due occurrences manually. Each apply is atomic and concurrent runs avoid duplicate postings.
