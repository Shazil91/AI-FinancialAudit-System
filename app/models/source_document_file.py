
import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class SourceDocumentFile(Base):
    __tablename__ = "source_document_files"

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "source_document_id"],
            [
                "source_documents.organization_id",
                "source_documents.id",
            ],
            ondelete="CASCADE",
            name="fk_source_document_files_organization_document",
        ),
        Index(
            "ix_source_document_files_organization",
            "organization_id",
        ),
    )

    # The document ID is also the primary key.
    # This guarantees one file per document.
    source_document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
    )

    # Organization that owns this file.
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )

    # Original binary file contents.
    # PostgreSQL stores this as BYTEA.
    file_data: Mapped[bytes] = mapped_column(
        LargeBinary,
        nullable=False,
    )

    # When the file was stored.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationship to the document metadata.
    source_document = relationship(
        "SourceDocument",
        back_populates="file",
    )
