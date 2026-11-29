from __future__ import annotations

from .income_repository import IncomeRepository
from .services import current_month_key, month_start, positive_amount


class IncomeService:
    def __init__(self, repository: IncomeRepository | None = None):
        self.repository = repository or IncomeRepository()

    @staticmethod
    def validate_source(source_name: str) -> str:
        cleaned = (source_name or "").strip()
        if not cleaned:
            raise ValueError("Income source name is required.")
        return cleaned

    @staticmethod
    def validate_amount(amount: float | str) -> float:
        return positive_amount(amount, "Income")

    def add_income(self, source_name: str, amount: float | str, month: str | None = None) -> dict:
        cleaned_source = self.validate_source(source_name)
        validated_amount = self.validate_amount(amount)
        target_month = current_month_key() if month is None else month_start(month).isoformat()[:7]
        return self.repository.add_income(target_month, cleaned_source, validated_amount)

    def list_income(self) -> list[dict]:
        return self.repository.list_all()

    def list_current_month_income(self) -> list[dict]:
        return self.repository.list_by_month(current_month_key())

    def update_income(self, income_id: int, source_name: str, amount: float | str) -> dict:
        if self.repository.get_by_id(income_id) is None:
            raise ValueError(f"Income with id {income_id} does not exist.")
        cleaned_source = self.validate_source(source_name)
        validated_amount = self.validate_amount(amount)
        updated = self.repository.update_by_id(income_id, cleaned_source, validated_amount)
        if updated is None:
            raise ValueError(f"Income with id {income_id} does not exist.")
        return updated

    def delete_income(self, income_id: int) -> bool:
        if not self.repository.delete_by_id(income_id):
            raise ValueError(f"Income with id {income_id} does not exist.")
        return True
