from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class SourceDocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    original_filename: str
    content_type: str
    file_size_bytes: int
    document_type: str
    status: str
    description: str | None
    uploaded_by: UUID | None
    uploaded_at: datetime