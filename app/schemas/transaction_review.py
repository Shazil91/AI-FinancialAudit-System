
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


ReviewStatus = Literal[
    "pending_review",
    "approved",
    "rejected",
    "needs_information",
]


class SourceDocumentSummary(BaseModel):
    id: UUID
    original_filename: str
    document_type: str
    status: str
    uploaded_at: datetime


class TransactionReviewItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    source_document_id: UUID
    source_locator: str
    source_page_number: int | None
    source_row_number: int | None
    evidence_text: str
    transaction_date: date | None
    description: str
    counterparty: str | None
    reference: str | None
    amount: Decimal
    currency: str | None
    direction: str
    suggested_account_code: str | None
    suggested_account_name: str | None
    extraction_confidence: Decimal
    classification_confidence: Decimal | None
    validation_issues: list
    review_status: ReviewStatus
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    review_note: str | None
    created_at: datetime
    updated_at: datetime
    source_document: SourceDocumentSummary


class TransactionReviewList(BaseModel):
    items: list[TransactionReviewItem]
    total: int
    limit: int
    offset: int


class ReviewActionRequest(BaseModel):
    note: str | None = Field(default=None, max_length=5000)


class TransactionCorrectionRequest(BaseModel):
    direction: Literal["debit", "credit"]
    suggested_account_code: str | None = Field(
        default=None,
        max_length=50,
    )
    note: str | None = Field(
        default=None,
        max_length=5000,
    )


class TransactionReviewActionResponse(BaseModel):
    candidate: TransactionReviewItem
    message: str
