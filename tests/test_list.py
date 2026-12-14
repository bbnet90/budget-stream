from contextlib import closing
from datetime import date
from importlib.metadata import EntryPoint
from pathlib import Path
import sqlite3
import tomllib

from wallet.db import SCHEMA
from wallet.panel import items

TODAY = date(2026, 11, 30)


def test_missing_and_uninitialized_give_an_empty_list(tmp_path, monkeypatch):
    path = tmp_path / "absent" / "wallet.db"
    monkeypatch.setenv("WALLET_DB_PATH", str(path))
    assert items(TODAY) == {"rows": []}
    assert not path.parent.exists()
    path.parent.mkdir()
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("CREATE TABLE unrelated(a)")
    assert items(TODAY) == {"rows": []}


def test_expenses_of_the_month_newest_first(tmp_path, monkeypatch):
    path = tmp_path / "wallet.db"
    monkeypatch.setenv("WALLET_DB_PATH", str(path))
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript(SCHEMA)
        conn.executescript("""
            INSERT INTO categories(name,kind) VALUES ('Market','required');
            INSERT INTO expenses(category_id,amount,expense_date,description) VALUES (1,1234.5,'2026-11-12','Haftalık   alışveriş');
            INSERT INTO expenses(category_id,amount,expense_date) VALUES (1,20,'2026-11-20');
            INSERT INTO expenses(category_id,amount,expense_date) VALUES (1,99,'2026-10-31');
        """)
        conn.commit()
    before = path.read_bytes()
    assert items(TODAY) == {"rows": [
        {"text": "20.11 Market", "value": "20,00"},
        {"text": "12.11 Haftalık alışveriş", "value": "1.234,50"},
    ]}
    assert path.read_bytes() == before


def test_list_is_capped(tmp_path, monkeypatch):
    path = tmp_path / "wallet.db"
    monkeypatch.setenv("WALLET_DB_PATH", str(path))
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript(SCHEMA)
        conn.execute("INSERT INTO categories(name,kind) VALUES ('x','required')")
        conn.executemany("INSERT INTO expenses(category_id,amount,expense_date) VALUES (1,1,?)",
                         [(f"2026-11-{day:02d}",) for day in range(1, 29)] * 3)
        conn.commit()
    assert len(items(TODAY)["rows"]) == 50


def test_entry_point():
    root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    group = "command_center.lists"
    spec = project["entry-points"][group]["budget"]
    assert EntryPoint("budget", spec, group).load() is items
