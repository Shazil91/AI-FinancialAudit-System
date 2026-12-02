from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.extracted_document import (
    ExtractedDocument,
    DocumentChunk,
)
from app.service.document_chunker import DocumentTextChunk


def save_extracted_document(
    session: Session,
    *,
    organization_id: UUID,
    source_document_id: UUID,
    extracted_text: str,
    chunks: list[DocumentTextChunk],
    extraction_version: str = "1",
) -> ExtractedDocument:
    """
    Save extracted text and its chunks.

    Does not commit. The caller controls the transaction.
    """

    if not extracted_text.strip():
        raise ValueError("Extracted text cannot be empty.")

    if not chunks:
        raise ValueError("At least one document chunk is required.")

    existing = session.scalar(
        select(ExtractedDocument)
        .where(
            ExtractedDocument.organization_id == organization_id,
            ExtractedDocument.source_document_id == source_document_id,
        )
        .with_for_update()
    )

    # Replace any previous extraction.
    if existing is not None:
        session.delete(existing)
        session.flush()
        

    extracted_document = ExtractedDocument(
        organization_id=organization_id,
        source_document_id=source_document_id,
        extracted_text=extracted_text,
        extraction_version=extraction_version,
    )

    session.add(extracted_document)
    session.flush()

    for chunk in chunks:

        session.add(
            DocumentChunk(
                organization_id=organization_id,
                extracted_document_id=extracted_document.id,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                page_number=chunk.page_number,
                char_start=chunk.char_start,
                char_end=chunk.char_end,
            )
        )

    session.flush()

    return extracted_document
