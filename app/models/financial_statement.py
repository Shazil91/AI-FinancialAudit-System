import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class FinancialStatementItem(Base):
    __tablename__ = "financial_statement_items"

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "source_document_id"],
            [
                "source_documents.organization_id",
                "source_documents.id",
            ],
            ondelete="RESTRICT",
            name="fk_financial_items_source_document",
        ),

        CheckConstraint(
            "statement_type IN "
            "('income_statement', "
            "'statement_of_financial_position', "
            "'cash_flow_statement', 'other')",
            name="ck_financial_items_statement_type",
        ),

        CheckConstraint(
            "page_number > 0",
            name="ck_financial_items_positive_page",
        ),

        CheckConstraint(
            "confidence >= 0 AND confidence <= 1",
            name="ck_financial_items_confidence",
        ),

        CheckConstraint(
            "amount = amount",
            name="ck_financial_items_valid_amount",
        ),

        Index(
            "ix_financial_items_organization_document",
            "organization_id",
            "source_document_id",
        ),

        Index(
            "ix_financial_items_statement_type",
            "organization_id",
            "statement_type",
        ),
    )

    # Unique identifier
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # Organization that owns this financial data
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )

    # Original uploaded document
    source_document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )

    # Type of financial statement
    statement_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    # Reporting period, e.g. Year ended 31 December 2025
    reporting_period: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    # Original line-item description from the PDF
    original_label: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    # Original amount representation, e.g. (1,400,000)
    reported_amount_text: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    # Normalized numeric amount for calculations
    amount: Mapped[Decimal] = mapped_column(
        Numeric(20, 4),
        nullable=False,
    )

    # Currency code, e.g. PKR
    currency: Mapped[str | None] = mapped_column(
        String(3),
        nullable=True,
    )

    # PDF page containing the reported figure
    page_number: Mapped[int] = mapped_column(
        nullable=False,
    )

    # Gemini confidence score
    confidence: Mapped[Decimal] = mapped_column(
        Numeric(5, 4),
        nullable=False,
    )

    # Exact text supporting the extracted figure
    evidence_quote: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    # Database creation timestamp
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )