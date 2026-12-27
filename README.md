# BudgetStream

BudgetStream is a personal finance and budgeting CLI built with Python, Typer, Rich, and SQLite. It helps you track monthly budgets, income, expenses, category spending, and recurring financial transactions from the terminal.

## Features

- Monthly budget tracking
- Income tracking by month
- Expense tracking with category assignment
- Required vs. discretionary expense categories
- Financial dashboard summary
- Daily available money calculation
- Budget and category reports
- Recurring transaction definitions and manual application
- Keyboard-driven interactive terminal mode with record editing

## Requirements

- Python 3.11 or newer

## Installation

From the source checkout, install the package:

```bash
python -m pip install .
```

## Usage

Run the CLI without arguments in a terminal to open the interactive menu. In the
menu, use the arrow keys to navigate, Enter to open or choose an item, Esc to
go back, and `q` to quit. Expenses and income show all recorded history.
Without an interactive terminal, the same command prints the static dashboard.

```bash
wallet
```

The interactive menu includes expenses, income, categories, the current
month's budget, recurring transactions, and a read-only report. Open a record
to edit its fields or delete it; text values are entered at normal terminal
prompts.

Common examples include the following commands.

```bash
wallet
wallet category list
wallet category add --name Insurance --kind required
wallet budget set --amount 30000
wallet income add --source "Salary" --amount 45000
wallet expense add --amount 500 --category Food
wallet report
wallet recurring list
```

To create a monthly expense, choose its first due date and apply it when due:

```bash
wallet recurring add --type expense --category Insurance --amount 125.50 --next-run 2026-12-01
wallet recurring apply
```

`wallet recurring apply` posts each missed monthly occurrence through today. Each occurrence uses its scheduled month. If a month is too short for the scheduled day, that month's entry is posted on its last day, and later months return to the scheduled day.

## Data storage

BudgetStream stores data in a local SQLite database. By default, it creates a database in your home directory under `.wallet/wallet.db` unless `WALLET_DB_PATH` is set.

The CLI commands and the interactive menu create the database and default categories on first use. This is intentional.

## Testing

Install the development extra and run the test suite from the checkout:

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
```

## Project structure

- `wallet/` — CLI, services, repositories, and database bootstrapping
- `tests/` — automated validation for dashboard, reports, expenses, budgets, income, recurring transactions, the interactive mode, and the command-center panel
- `pyproject.toml` — project metadata, packaging configuration, and the `command_center.panels` entry point

## License

BudgetStream is available under the [MIT License](LICENSE).

## command-center panel

The budget panel is registered as the `budget` entry point in the
`command_center.panels` group. It shows the current month's budget, spending,
remaining balance, and daily allowance from the dashboard service.

- The panel respects `WALLET_DB_PATH`.
- It opens the existing database read-only. It never creates directories,
  database files, tables, or default categories.
- If no database exists yet, or the database has not been initialized, it shows
  a short setup hint instead.

The same `budget` module also registers a list in the `command_center.lists`
group (`wallet.panel:items`): this month's expenses, newest first, one per line
with the amount on the right (at most 50). It is read-only in the same way and
is empty when no database exists yet.

Pressing Enter on the panel opens the interactive menu with the same Python
interpreter that runs command-center (`python -m wallet`). This works without
`wallet` being on PATH. Unlike the panel, the interactive menu initializes the
database and default categories on first run, as described under Data storage.
