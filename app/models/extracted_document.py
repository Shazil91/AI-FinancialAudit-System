
import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class ExtractedDocument(Base):
    __tablename__ = "extracted_documents"

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "source_document_id"],
            ["source_documents.organization_id", "source_documents.id"],
            ondelete="CASCADE",
            name="fk_extracted_documents_source_document",
        ),
        UniqueConstraint(
            "organization_id",
            "id",
            name="uq_extracted_documents_organization_id_id",
        ),
        UniqueConstraint(
            "organization_id",
            "source_document_id",
            name="uq_extracted_documents_organization_source",
        ),
        Index(
            "ix_extracted_documents_organization",
            "organization_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )

    source_document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )

    extracted_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    extraction_version: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="1",
        server_default="1",
    )

    extracted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    source_document = relationship(
        "SourceDocument",
        back_populates="extracted_document",
    )

    chunks = relationship(
        "DocumentChunk",
        back_populates="extracted_document",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="DocumentChunk.chunk_index",
    )


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "extracted_document_id"],
            ["extracted_documents.organization_id", "extracted_documents.id"],
            ondelete="CASCADE",
            name="fk_document_chunks_extracted_document",
        ),
        CheckConstraint(
            "chunk_index >= 0",
            name="ck_document_chunks_nonnegative_index",
        ),
        CheckConstraint(
            "char_start >= 0 AND char_end > char_start",
            name="ck_document_chunks_valid_char_range",
        ),
        CheckConstraint(
            "page_number IS NULL OR page_number > 0",
            name="ck_document_chunks_valid_page_number",
        ),
        CheckConstraint(
            "length(trim(content)) > 0",
            name="ck_document_chunks_nonempty_content",
        ),
        UniqueConstraint(
            "organization_id",
            "extracted_document_id",
            "chunk_index",
            name="uq_document_chunks_extraction_index",
        ),
        Index(
            "ix_document_chunks_extracted_document",
            "organization_id",
            "extracted_document_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )

    extracted_document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )

    chunk_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    page_number: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    char_start: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    char_end: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    extracted_document = relationship(
        "ExtractedDocument",
        back_populates="chunks",
    )
