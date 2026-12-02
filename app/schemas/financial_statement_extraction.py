from typing import Literal

from pydantic import BaseModel, Field


class FinancialStatementItem(BaseModel):
    """One reported financial figure extracted from a document."""

    original_label: str = Field(
        min_length=1,
        description="The exact line-item description from the document.",
    )

    amount: str = Field(
        min_length=1,
        description="The reported amount as text, preserving its original precision.",
    )

    currency: str | None = Field(
        default=None,
        description="Currency code, such as PKR or USD.",
    )

    page_number: int = Field(
        ge=1,
        description="The PDF page containing this figure.",
    )

    confidence: float = Field(
        ge=0.0,
        le=1.0,
    )

    evidence_quote: str = Field(
        min_length=1,
        description="A short exact quotation supporting the extracted figure.",
    )


class FinancialStatementExtraction(BaseModel):
    """Structured financial statement extraction result."""

    statement_type: Literal[
        "income_statement",
        "statement_of_financial_position",
        "cash_flow_statement",
        "other",
    ]

    reporting_period: str | None = None

    currency: str | None = None

    items: list[FinancialStatementItem] = Field(
        min_length=1,
        description="Financial line items found in the document.",
    )