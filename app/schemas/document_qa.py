from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DocumentQuestionRequest(BaseModel):
    organization_id: UUID

    question: str = Field(
        min_length=3,
        max_length=4000,
    )

    limit: int = Field(
        default=5,
        ge=1,
        le=10,
    )


class DocumentSourceResponse(BaseModel):
    filename: str
    page_number: int | None
    chunk_index: int
    similarity_score: float


class DocumentQuestionResponse(BaseModel):
    answer: str
    sources: list[DocumentSourceResponse]