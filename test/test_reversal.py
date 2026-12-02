
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models.accounting import JournalEntry, JournalLine
from app.service.ledger import create_draft_entry, post_entry
from app.service.reversal import (
    ReversalError,
    reverse_posted_entry,
)


def create_posted_original(session, setup):
    """Create a posted cash sale to use in reversal tests."""

    entry = create_draft_entry(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
        reference="ORIGINAL-001",
        entry_date=date(2026, 1, 10),
        description="Original cash sale",
        lines=[
            {
                "account_id": setup["cash"].id,
                "debit": Decimal("1000.0000"),
                "credit": Decimal("0.0000"),
                "description": "Cash received",
            },
            {
                "account_id": setup["revenue"].id,
                "debit": Decimal("0.0000"),
                "credit": Decimal("1000.0000"),
                "description": "Sales revenue",
            },
        ],
    )

    post_entry(session, entry_id=entry.id)
    return entry


def test_reversal_is_balanced_and_posted(session, accounting_setup):
    setup = accounting_setup
    original = create_posted_original(session, setup)

    reversal = reverse_posted_entry(
        session,
        organization_id=setup["organization"].id,
        original_entry_id=original.id,
        reversal_period_id=setup["period"].id,
        reversal_date=date(2026, 1, 15),
        reversal_reference="REV-001",
    )

    session.flush()

    reversal_lines = session.scalars(
        select(JournalLine)
        .where(JournalLine.entry_id == reversal.id)
        .order_by(JournalLine.line_no)
    ).all()

    assert reversal.status == "posted"
    assert reversal.reversal_of_entry_id == original.id
    assert sum(
        (line.debit for line in reversal_lines),
        Decimal("0.0000"),
    ) == Decimal("1000.0000")
    assert sum(
        (line.credit for line in reversal_lines),
        Decimal("0.0000"),
    ) == Decimal("1000.0000")

    # The original debit becomes a reversal credit, and vice versa.
    assert reversal_lines[0].debit == Decimal("0.0000")
    assert reversal_lines[0].credit == Decimal("1000.0000")
    assert reversal_lines[1].debit == Decimal("1000.0000")
    assert reversal_lines[1].credit == Decimal("0.0000")


def test_duplicate_reversal_is_rejected(session, accounting_setup):
    setup = accounting_setup
    original = create_posted_original(session, setup)

    reverse_posted_entry(
        session,
        organization_id=setup["organization"].id,
        original_entry_id=original.id,
        reversal_period_id=setup["period"].id,
        reversal_date=date(2026, 1, 15),
        reversal_reference="REV-002",
    )

    with pytest.raises(
        ReversalError,
        match="already been reversed",
    ):
        reverse_posted_entry(
            session,
            organization_id=setup["organization"].id,
            original_entry_id=original.id,
            reversal_period_id=setup["period"].id,
            reversal_date=date(2026, 1, 16),
            reversal_reference="REV-003",
        )


def test_reversal_preserves_original_entry_and_lines(
    session,
    accounting_setup,
):
    setup = accounting_setup
    original = create_posted_original(session, setup)

    original_id = original.id
    original_reference = original.reference
    original_description = original.description
    original_date = original.entry_date
    original_status = original.status

    original_lines_before = [
        (line.account_id, line.debit, line.credit, line.description)
        for line in session.scalars(
            select(JournalLine)
            .where(JournalLine.entry_id == original.id)
            .order_by(JournalLine.line_no)
        ).all()
    ]

    reverse_posted_entry(
        session,
        organization_id=setup["organization"].id,
        original_entry_id=original.id,
        reversal_period_id=setup["period"].id,
        reversal_date=date(2026, 1, 15),
        reversal_reference="REV-004",
    )

    session.flush()
    session.refresh(original)

    original_lines_after = [
        (line.account_id, line.debit, line.credit, line.description)
        for line in session.scalars(
            select(JournalLine)
            .where(JournalLine.entry_id == original.id)
            .order_by(JournalLine.line_no)
        ).all()
    ]

    assert original.id == original_id
    assert original.reference == original_reference
    assert original.description == original_description
    assert original.entry_date == original_date
    assert original.status == original_status == "posted"
    assert original.reversal_of_entry_id is None
    assert original_lines_after == original_lines_before


def test_reversal_is_rejected_for_closed_period(
    session,
    accounting_setup,
):
    setup = accounting_setup
    original = create_posted_original(session, setup)

    setup["period"].is_closed = True
    session.flush()

    with pytest.raises(
        ReversalError,
        match="closed accounting period",
    ):
        reverse_posted_entry(
            session,
            organization_id=setup["organization"].id,
            original_entry_id=original.id,
            reversal_period_id=setup["period"].id,
            reversal_date=date(2026, 1, 15),
            reversal_reference="REV-005",
        )


def test_reversal_date_must_be_inside_selected_period(
    session,
    accounting_setup,
):
    setup = accounting_setup
    original = create_posted_original(session, setup)

    with pytest.raises(
        ReversalError,
        match="must fall within",
    ):
        reverse_posted_entry(
            session,
            organization_id=setup["organization"].id,
            original_entry_id=original.id,
            reversal_period_id=setup["period"].id,
            reversal_date=date(2027, 1, 1),
            reversal_reference="REV-006",
        )


def test_only_posted_entries_can_be_reversed(
    session,
    accounting_setup,
):
    setup = accounting_setup

    draft = create_draft_entry(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
        reference="DRAFT-001",
        entry_date=date(2026, 1, 10),
        description="Draft cash sale",
        lines=[
            {
                "account_id": setup["cash"].id,
                "debit": Decimal("100.0000"),
                "credit": Decimal("0.0000"),
            },
            {
                "account_id": setup["revenue"].id,
                "debit": Decimal("0.0000"),
                "credit": Decimal("100.0000"),
            },
        ],
    )

    with pytest.raises(
        ReversalError,
        match="Only a posted",
    ):
        reverse_posted_entry(
            session,
            organization_id=setup["organization"].id,
            original_entry_id=draft.id,
            reversal_period_id=setup["period"].id,
            reversal_date=date(2026, 1, 15),
            reversal_reference="REV-007",
        )
