from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CreateDraftJournalRequest(BaseModel):
    organization_id: UUID
    period_id: UUID
    debit_account_id: UUID
    credit_account_id: UUID
    is_simulated: bool = False


class DraftJournalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    journal_entry_id: UUID
    transaction_candidate_id: UUID | None = None
    is_simulated: bool = False
    organization_id: UUID
    period_id: UUID
    reference: str
    entry_date: date
    description: str
    status: str
    debit_total: Decimal
    credit_total: Decimal
    message: str