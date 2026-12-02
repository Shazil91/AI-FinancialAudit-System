
import os
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models.accounting import (
    Account,
    AccountingPeriod,
    JournalEntry,
    JournalLine,
)
from app.models.accounting import Organization
from app.service.ledger import (
    LedgerError,
    create_and_post_entry,
    create_draft_entry,
    post_entry,
)


# ---------------------------------------------------------
# PostgreSQL TEST DATABASE
# ---------------------------------------------------------



def balanced_lines(cash_id, revenue_id):
    """Record PKR 50,000 received from a customer."""
    return [
        {
            "account_id": cash_id,
            "debit": "50000.0000",
            "credit": "0",
            "description": "Cash received",
        },
        {
            "account_id": revenue_id,
            "debit": "0",
            "credit": "50000.0000",
            "description": "Sales revenue earned",
        },
    ]


def create_entry(session, setup, *, lines=None, reference=None):
    """Create a draft entry using the actual ledger service."""
    return create_draft_entry(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
        reference=reference or f"TEST-{uuid4()}",
        entry_date=date(2026, 3, 15),
        description="Test customer transaction",
        lines=(
            lines
            if lines is not None
            else balanced_lines(
                setup["cash"].id,
                setup["revenue"].id,
            )
        ),
    )


# ---------------------------------------------------------
# LEDGER VALIDATION TESTS
# ---------------------------------------------------------

def test_create_draft_entry(session, accounting_setup):
    entry = create_entry(session, accounting_setup)

    assert entry.status == "draft"
    assert len(entry.lines) == 2
    assert entry.lines[0].debit == Decimal("50000.0000")
    assert entry.lines[1].credit == Decimal("50000.0000")


def test_post_balanced_entry(session, accounting_setup):
    entry = create_entry(session, accounting_setup)

    posted = post_entry(session, entry_id=entry.id)

    assert posted.status == "posted"
    assert posted.posted_at is not None


def test_cannot_post_same_entry_twice(session, accounting_setup):
    entry = create_entry(session, accounting_setup)

    post_entry(session, entry_id=entry.id)

    with pytest.raises(LedgerError, match="Only draft"):
        post_entry(session, entry_id=entry.id)


def test_unbalanced_entry_cannot_be_posted(session, accounting_setup):
    setup = accounting_setup

    lines = [
        {
            "account_id": setup["cash"].id,
            "debit": "50000",
            "credit": "0",
        },
        {
            "account_id": setup["revenue"].id,
            "debit": "0",
            "credit": "40000",
        },
    ]

    entry = create_entry(session, setup, lines=lines)

    with pytest.raises(LedgerError, match="does not balance"):
        post_entry(session, entry_id=entry.id)


def test_negative_amount_is_rejected(session, accounting_setup):
    setup = accounting_setup

    lines = [
        {
            "account_id": setup["cash"].id,
            "debit": "-100",
            "credit": "0",
        },
        {
            "account_id": setup["revenue"].id,
            "debit": "0",
            "credit": "100",
        },
    ]

    with pytest.raises(LedgerError, match="cannot be negative"):
        create_entry(session, setup, lines=lines)


def test_amount_with_more_than_four_decimal_places_is_rejected(
    session,
    accounting_setup,
):
    setup = accounting_setup

    lines = [
        {
            "account_id": setup["cash"].id,
            "debit": "100.00001",
            "credit": "0",
        },
        {
            "account_id": setup["revenue"].id,
            "debit": "0",
            "credit": "100.00001",
        },
    ]

    with pytest.raises(LedgerError, match="four decimal places"):
        create_entry(session, setup, lines=lines)


def test_entry_date_outside_period_is_rejected(
    session,
    accounting_setup,
):
    setup = accounting_setup

    with pytest.raises(LedgerError, match="inside the accounting period"):
        create_draft_entry(
            session,
            organization_id=setup["organization"].id,
            period_id=setup["period"].id,
            reference=f"TEST-{uuid4()}",
            entry_date=date(2027, 1, 1),
            description="Outside reporting period",
            lines=balanced_lines(
                setup["cash"].id,
                setup["revenue"].id,
            ),
        )


def test_closed_period_rejects_new_entry(session, accounting_setup):
    setup = accounting_setup
    setup["period"].is_closed = True
    session.flush()

    with pytest.raises(LedgerError, match="period is closed"):
        create_entry(session, setup)


def test_inactive_account_is_rejected(session, accounting_setup):
    setup = accounting_setup
    setup["cash"].is_active = False
    session.flush()

    with pytest.raises(LedgerError, match="is inactive"):
        create_entry(session, setup)


def test_account_from_another_organization_is_rejected(
    session,
    accounting_setup,
):
    setup = accounting_setup

    other_organization = Organization(
        id=uuid4(),
        name="Another Test Company",
        functional_currency="PKR",
    )
    session.add(other_organization)
    session.flush()

    other_account = Account(
        organization_id=other_organization.id,
        code="1000",
        name="Other Company's Cash",
        account_type="asset",
        is_active=True,
    )
    session.add(other_account)
    session.flush()

    lines = [
        {
            "account_id": other_account.id,
            "debit": "100",
            "credit": "0",
        },
        {
            "account_id": setup["revenue"].id,
            "debit": "0",
            "credit": "100",
        },
    ]

    with pytest.raises(LedgerError, match="does not belong"):
        create_entry(session, setup, lines=lines)


def test_create_and_post_entry(session, accounting_setup):
    setup = accounting_setup

    entry = create_and_post_entry(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
        reference=f"TEST-{uuid4()}",
        entry_date=date(2026, 3, 15),
        description="Create and post customer receipt",
        lines=balanced_lines(
            setup["cash"].id,
            setup["revenue"].id,
        ),
    )

    assert entry.status == "posted"
    assert len(entry.lines) == 2
    assert entry.posted_at is not None
    
def test_cannot_post_draft_when_account_becomes_inactive(
    session,
    accounting_setup,
):
    setup = accounting_setup

    # Create a valid draft while both accounts are active.
    entry = create_entry(session, setup)

    assert entry.status == "draft"

    # Deactivate an account after draft creation.
    setup["cash"].is_active = False
    session.flush()

    # Posting must reject the inactive account.
    with pytest.raises(LedgerError, match="is inactive"):
        post_entry(session, entry_id=entry.id)

    # The entry must not become posted.
    assert entry.status == "draft"
