from typing import Literal

from pydantic import BaseModel, Field


class DocumentClassification(BaseModel):
    """
    Validated AI classification result for an uploaded document.
    """

    document_type: Literal[
        "invoice",
        "receipt",
        "bank_statement",
        "general_ledger",
        "financial_statement",
        "trial_balance",
        "contract",
        "other",
    ]

    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="AI confidence score between 0 and 1.",
    )

    reason: str = Field(
        min_length=1,
        description="Brief explanation for the classification.",
    )

