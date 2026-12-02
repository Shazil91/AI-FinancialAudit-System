
from pydantic import BaseModel, ConfigDict, Field


class FindingExplanation(BaseModel):
    """AI-generated explanation for one deterministic audit finding."""

    model_config = ConfigDict(extra="forbid")

    finding_id: str = Field(min_length=1)
    explanation: str = Field(min_length=1)
    risk_context: str = Field(min_length=1)
    recommended_actions: list[str] = Field(min_length=1)
    limitations: str = Field(min_length=1)


class AuditExplanationResponse(BaseModel):
    """Validated structured response from Gemini."""

    model_config = ConfigDict(extra="forbid")

    explanations: list[FindingExplanation]
