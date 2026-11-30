from contextlib import closing
from datetime import date
from importlib.metadata import EntryPoint
from pathlib import Path
import os
import subprocess
import sys
import tomllib
import sqlite3

import pytest

from wallet.dashboard_repository import DashboardRepository
from wallet.dashboard_service import DashboardService
from wallet.db import SCHEMA
from wallet.panel import format_amount, panel

TODAY = date(2026, 11, 30)


def test_missing_and_uninitialized(tmp_path, monkeypatch):
    path = tmp_path / "absent" / "wallet.db"
    monkeypatch.setenv("WALLET_DB_PATH", str(path))
    missing = panel(TODAY)
    assert missing["lines"] == ["Henüz veri yok.", "Başlamak için:", "wallet budget set --amount <tutar>"]
    assert not path.parent.exists()
    path.parent.mkdir()
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("CREATE TABLE unrelated(a)")
    before = path.read_bytes(), path.stat().st_mtime_ns
    assert panel(TODAY) == missing
    assert before == (path.read_bytes(), path.stat().st_mtime_ns)
    assert list(path.parent.iterdir()) == [path]


def test_month(tmp_path, monkeypatch):
    path = tmp_path / "a#b?.db"
    monkeypatch.setenv("WALLET_DB_PATH", str(path))
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript(SCHEMA)
        assert "Bu ay için bütçe belirlenmemiş." in panel(TODAY)["lines"]
        assert conn.execute("SELECT count(*) FROM categories").fetchone() == (0,)
        conn.executescript("""
            INSERT INTO categories(name,kind) VALUES ('x','required');
            INSERT INTO expenses(category_id,amount,expense_date) VALUES (1,1234.5,'2026-11-12');
        """)
        assert panel(TODAY)["lines"][-1] == "Harcanan 1.234,50"
        conn.execute("INSERT INTO budgets(month,monthly_budget,currency) VALUES ('2026-11',1000,'EUR')")
        conn.commit()
    summary = DashboardService(DashboardRepository()).get_monthly_summary(today=TODAY)
    result = panel(TODAY)
    assert result["title"] == "Bütçe"
    assert result["lines"] == [
        f"2026-11 · Bütçe {format_amount(summary['budget'])} EUR",
        f"Harcanan {format_amount(summary['total_expenses'])} (%{summary['budget_usage_percentage']:.0f})",
        f"Kalan {format_amount(summary['remaining_budget'])}",
        f"Günlük kullanılabilir: {format_amount(summary['daily_available'])} ({summary['days_remaining']} gün)",
    ]
    assert result["lines"][2] == "Kalan -234,50"
    assert all(isinstance(s, str) and len(s) <= 44 for s in result["lines"])
    with DashboardRepository(read_only=True)._connect() as conn, pytest.raises(sqlite3.OperationalError, match="readonly"):
        conn.execute("DELETE FROM budgets")


def test_entry_point():
    root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    group = "command_center.panels"
    spec = project["entry-points"][group]["budget"]
    assert EntryPoint("budget", spec, group).load() is panel
    env = dict(os.environ, PYTHONPATH=str(root / "."))
    subprocess.run([sys.executable, "-c", "import sys; import wallet.panel; "
                    "assert 'command_center' not in sys.modules"], env=env, check=True)


def test_panel_opens_interactive_mode_with_the_running_interpreter(tmp_path, monkeypatch):
    monkeypatch.setenv("WALLET_DB_PATH", str(tmp_path / "missing.db"))

    assert panel(TODAY)["open"] == [sys.executable, "-m", "wallet"]
