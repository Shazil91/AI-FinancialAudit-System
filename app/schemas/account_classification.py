from pydantic import BaseModel, Field


class AccountClassificationResult(BaseModel):
    """Gemini's suggested account for one extracted transaction."""

    account_code: str | None = Field(
        default=None,
        description="Exact account code selected from the supplied Chart of Accounts. Null if no account is suitable.",
    )

    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Confidence that the selected account is appropriate.",
    )

    explanation: str = Field(
        min_length=1,
        description="Brief explanation based only on the transaction evidence and supplied account descriptions.",
    )