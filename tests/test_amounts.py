import pytest
from typer.testing import CliRunner

from wallet.cli import app
from wallet.services import positive_amount


@pytest.mark.parametrize(
    ("text", "value"), [("12,50", 12.5), (" 12,5 ", 12.5), ("12.50", 12.5), ("1250", 1250), (12.5, 12.5)]
)
def test_decimal_comma_and_point(text, value):
    assert positive_amount(text, "Expense") == value


@pytest.mark.parametrize("text", ["1,250", "1.250,50", "1,2,3", "abc", ""])
def test_unclear_amount_is_refused_with_a_clear_message(text):
    with pytest.raises(ValueError, match="must be a number"):
        positive_amount(text, "Expense")


@pytest.mark.parametrize("text", ["0", "-1", "-1,50", "nan", "inf"])
def test_non_positive_amount_is_refused(text):
    with pytest.raises(ValueError, match="greater than 0"):
        positive_amount(text, "Expense")


@pytest.mark.parametrize(
    "command",
    [
        ["budget", "set"],
        ["income", "add", "--source", "Salary"],
        ["expense", "add", "--category", "Food"],
        ["recurring", "add", "--type", "income", "--source", "Salary", "--next-run", "2027-01-31"],
    ],
)
def test_commands_accept_decimal_comma(command, tmp_path, monkeypatch):
    monkeypatch.setenv("WALLET_DB_PATH", str(tmp_path / "wallet.db"))
    good = CliRunner().invoke(app, [*command, "--amount", "12,50"])
    assert good.exit_code == 0, good.output
    bad = CliRunner().invoke(app, [*command, "--amount", "abc"])
    assert bad.exit_code == 1
