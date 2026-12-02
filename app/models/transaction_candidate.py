
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TransactionCandidate(Base):
    """
    A transaction extracted from an uploaded financial document.

    This is a candidate record, not a posted accounting transaction.
    Human approval and accounting validation are required before
    journal entries can be created.
    """

    __tablename__ = "transaction_candidates"

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "source_document_id"],
            [
                "source_documents.organization_id",
                "source_documents.id",
            ],
            ondelete="RESTRICT",
            name="fk_transaction_candidates_source_document",
        ),
        
        UniqueConstraint(
          "organization_id",
          "id",
          name="uq_transaction_candidates_organization_id_id",
        ),
        
        UniqueConstraint(
            "organization_id",
            "source_document_id",
            "source_locator",
            name="uq_transaction_candidates_source_locator",
        ),

        CheckConstraint(
            "amount > 0",
            name="ck_transaction_candidates_positive_amount",
        ),

        CheckConstraint(
            "direction IN ('debit', 'credit', 'unknown')",
            name="ck_transaction_candidates_direction",
        ),

        CheckConstraint(
            "review_status IN "
            "('pending_review', 'approved', 'rejected', 'needs_information')",
            name="ck_transaction_candidates_review_status",
        ),

        CheckConstraint(
            "extraction_confidence >= 0 "
            "AND extraction_confidence <= 1",
            name="ck_transaction_candidates_extraction_confidence",
        ),

        CheckConstraint(
            "classification_confidence IS NULL OR "
            "(classification_confidence >= 0 "
            "AND classification_confidence <= 1)",
            name="ck_transaction_candidates_classification_confidence",
        ),

        CheckConstraint(
            "source_page_number IS NULL OR source_page_number > 0",
            name="ck_transaction_candidates_positive_page",
        ),

        CheckConstraint(
            "source_row_number IS NULL OR source_row_number > 0",
            name="ck_transaction_candidates_positive_row",
        ),

        Index(
            "ix_transaction_candidates_organization",
            "organization_id",
        ),

        Index(
            "ix_transaction_candidates_document",
            "organization_id",
            "source_document_id",
        ),

        Index(
            "ix_transaction_candidates_review",
            "organization_id",
            "review_status",
        ),

        Index(
            "ix_transaction_candidates_date",
            "organization_id",
            "transaction_date",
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

    # Stable location, e.g. pdf:page:1:transaction:1
    # or csv:row:2 or xlsx:sheet:Sheet1:row:2.
    source_locator: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    source_page_number: Mapped[int | None] = mapped_column(
        nullable=True,
    )

    source_row_number: Mapped[int | None] = mapped_column(
        nullable=True,
    )

    evidence_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    transaction_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )

    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    counterparty: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    reference: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    # Store the positive absolute amount.
    # Direction is stored separately.
    amount: Mapped[Decimal] = mapped_column(
        Numeric(20, 4),
        nullable=False,
    )

    currency: Mapped[str | None] = mapped_column(
        String(3),
        nullable=True,
    )

    direction: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default="unknown",
        server_default="unknown",
    )

    # AI account suggestion. This is not an actual account posting.
    suggested_account_code: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    suggested_account_name: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    extraction_confidence: Mapped[Decimal] = mapped_column(
        Numeric(5, 4),
        nullable=False,
    )

    classification_confidence: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4),
        nullable=True,
    )

    # Deterministic validation findings.
    validation_issues: Mapped[list] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        server_default="[]",
    )

    # Preserve the structured extraction returned by the AI.
    raw_extraction: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    # All new candidates start in pending_review.
    review_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="pending_review",
        server_default="pending_review",
    )

    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )

    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    review_note: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
