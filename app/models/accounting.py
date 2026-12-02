
# app/models/accounting.py

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    and_,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import (
    Mapped,
    mapped_column,
    relationship,
    foreign,
)

from app.db.base import Base


class AccountingPeriod(Base):
    __tablename__ = "accounting_periods"

    __table_args__ = (
        CheckConstraint(
            "start_date <= end_date",
            name="ck_accounting_period_dates",
        ),
        UniqueConstraint(
            "organization_id",
            "id",
            name="uq_accounting_periods_organization_id_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    start_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )

    end_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )

    is_closed: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )

    organization: Mapped["Organization"] = relationship(
        back_populates="periods",
    )


class Account(Base):
    __tablename__ = "accounts"

    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "id",
            name="uq_accounts_organization_id_id",
        ),
        CheckConstraint(
            "account_type IN "
            "('asset', 'liability', 'equity', 'revenue', 'expense')",
            name="ck_account_type",
        ),
        CheckConstraint(
            "cash_flow_category IS NULL OR "
            "cash_flow_category IN "
            "('operating', 'investing', 'financing')",
            name="ck_account_cash_flow_category",
        ),
        CheckConstraint(
            "is_cash_equivalent = false OR cash_flow_category IS NULL",
            name="ck_cash_equivalent_no_cash_flow_category",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    code: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    name: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )

    account_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    is_cash_equivalent: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )

    cash_flow_category: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
        default=None,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    journal_lines: Mapped[list["JournalLine"]] = relationship(
        back_populates="account",
    )

    organization: Mapped["Organization"] = relationship(
        back_populates="accounts",
    )


class JournalEntry(Base):
    __tablename__ = "journal_entries"

    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "reference",
            name="uq_journal_organization_reference",
        ),
        UniqueConstraint(
            "organization_id",
            "reversal_of_entry_id",
            name="uq_journal_entry_organization_reversal",
        ),
        UniqueConstraint(
            "organization_id",
            "id",
            name="uq_journal_entries_organization_id_id",
        ),
        UniqueConstraint(
            "organization_id",
            "source_transaction_candidate_id",
            name="uq_journal_entry_organization_transaction_candidate",
        ),
        CheckConstraint(
            "status IN ('draft', 'posted', 'reversed')",
            name="ck_journal_entry_status",
        ),

        # Source document must belong to the same organization.
        ForeignKeyConstraint(
            ["organization_id", "source_document_id"],
            [
                "source_documents.organization_id",
                "source_documents.id",
            ],
            name="fk_journal_entry_source_document_same_organization",
            ondelete="RESTRICT",
        ),

        # Source transaction candidate must belong to the same organization.
        ForeignKeyConstraint(
            ["organization_id", "source_transaction_candidate_id"],
            [
                "transaction_candidates.organization_id",
                "transaction_candidates.id",
            ],
            name="fk_journal_entry_transaction_candidate_same_organization",
            ondelete="RESTRICT",
        ),

        # Accounting period must belong to the same organization.
        ForeignKeyConstraint(
            ["organization_id", "period_id"],
            [
                "accounting_periods.organization_id",
                "accounting_periods.id",
            ],
            name="fk_journal_entry_period_same_organization",
            ondelete="RESTRICT",
        ),

        # Reversed journal entry must belong to the same organization.
        ForeignKeyConstraint(
            ["organization_id", "reversal_of_entry_id"],
            [
                "journal_entries.organization_id",
                "journal_entries.id",
            ],
            name="fk_journal_entry_reversal_same_organization",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    period_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )

    reference: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    entry_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
    )

    description: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="draft",
    )
    
    is_simulated: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )

    source_document_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )

    source_transaction_candidate_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )

    reversal_of_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    posted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    lines: Mapped[list["JournalLine"]] = relationship(
        back_populates="entry",
        order_by="JournalLine.line_no",
        overlaps="journal_lines",
    )


class JournalLine(Base):
    __tablename__ = "journal_lines"

    __table_args__ = (
        UniqueConstraint(
            "entry_id",
            "line_no",
            name="uq_journal_line_number",
        ),
        CheckConstraint(
            "debit >= 0 AND credit >= 0",
            name="ck_journal_line_nonnegative",
        ),
        CheckConstraint(
            "(debit > 0 AND credit = 0) OR "
            "(credit > 0 AND debit = 0)",
            name="ck_journal_line_one_side",
        ),

        # Journal entry must belong to the same organization.
        ForeignKeyConstraint(
            ["organization_id", "entry_id"],
            [
                "journal_entries.organization_id",
                "journal_entries.id",
            ],
            name="fk_journal_line_entry_same_organization",
            ondelete="RESTRICT",
        ),

        # Account must belong to the same organization.
        ForeignKeyConstraint(
            ["organization_id", "account_id"],
            [
                "accounts.organization_id",
                "accounts.id",
            ],
            name="fk_journal_line_account_same_organization",
            ondelete="RESTRICT",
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
        index=True,
    )

    entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
        index=True,
    )

    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
        index=True,
    )

    line_no: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )

    debit: Mapped[Decimal] = mapped_column(
        Numeric(20, 4),
        nullable=False,
        default=Decimal("0"),
    )

    credit: Mapped[Decimal] = mapped_column(
        Numeric(20, 4),
        nullable=False,
        default=Decimal("0"),
    )

    entry: Mapped["JournalEntry"] = relationship(
        back_populates="lines",
        primaryjoin=lambda: and_(
            JournalLine.organization_id == JournalEntry.organization_id,
            foreign(JournalLine.entry_id) == JournalEntry.id,
        ),
        overlaps="journal_lines",
    )

    account: Mapped["Account"] = relationship(
        back_populates="journal_lines",
        primaryjoin=lambda: and_(
            JournalLine.organization_id == Account.organization_id,
            foreign(JournalLine.account_id) == Account.id,
        ),
        overlaps="lines",
    )


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    name: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )

    functional_currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="PKR",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    periods: Mapped[list["AccountingPeriod"]] = relationship(
        back_populates="organization",
    )

    accounts: Mapped[list["Account"]] = relationship(
        back_populates="organization",
    )
