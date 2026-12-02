from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.schemas.document_classification import DocumentClassification


class DocumentProcessingResponse(BaseModel):
    document_id: UUID
    document_type: str
    status: Literal["processed", "needs_review"]
    classification: DocumentClassification