from datetime import date
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ReconciliationDateRange(BaseModel):
    start_date: date | None = None
    end_date: date | None = None


class ReconciliationSummary(BaseModel):
    matched: int = Field(ge=0)
    unmatched: int = Field(ge=0)
    amount_mismatch: int = Field(ge=0)
    date_mismatch: int = Field(ge=0)
    currency_mismatch: int = Field(ge=0)
    possible_duplicate: int = Field(ge=0)
    needs_review: int = Field(ge=0)


class TransactionReconciliationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    organization_id: UUID
    date_range: ReconciliationDateRange
    tolerance_days: int = Field(ge=0)
    records_examined: int = Field(ge=0)
    bank_transactions_examined: int = Field(ge=0)
    comparison_transactions_examined: int = Field(ge=0)
    summary: ReconciliationSummary
    results: list[dict[str, Any]]
    unmatched_comparison_transactions: list[dict[str, Any]]
    limitations: list[str]
