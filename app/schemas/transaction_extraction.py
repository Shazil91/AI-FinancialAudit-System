
from typing import Literal

from pydantic import BaseModel, Field


class ExtractedTransaction(BaseModel):
    """One transaction explicitly identified in a source document."""
    transaction_date: str | None = Field(
        default=None,
        description="Transaction date exactly as identified. Use YYYY-MM-DD when unambiguous; otherwise null.",
    )

    description: str = Field(
        min_length=1,
        description="Description of the transaction based only on the source.",
    )

    counterparty: str | None = Field(
        default=None,
        description="Vendor, customer, payer, or payee if explicitly identified.",
    )

    reference: str | None = Field(
        default=None,
        description="Invoice number, cheque number, transaction ID, or other reference.",
    )

    amount: str = Field(
        min_length=1,
        description="Positive transaction amount as text. Preserve the original digits and precision.",
    )

    currency: str | None = Field(
        default=None,
        description="Explicit currency code such as PKR, USD, or EUR. Null if unknown.",
    )

    direction: Literal[
        "debit",
        "credit",
        "unknown",
    ] = Field(
        description="Debit or credit only when the source clearly establishes it. Otherwise unknown.",
    )

    evidence_quote: str = Field(
        min_length=1,
        description="Short exact quotation from the source supporting this transaction.",
    )

    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Confidence that the extracted transaction accurately represents the source.",
    )


class TransactionExtractionResult(BaseModel):
    """Structured transaction extraction result."""

    transactions: list[ExtractedTransaction] = Field(
        default_factory=list,
        description="Transactions explicitly present in the supplied source evidence. Empty if none are identifiable.",
    )
