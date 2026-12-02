from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from app.models.accounting import JournalEntry, JournalLine
from app.service.general_ledger import (
    GeneralLedgerError,
    build_general_ledger,
)
from app.service.ledger import create_draft_entry, post_entry


def _create_and_post_entry(
    session,
    setup,
    *,
    reference,
    entry_date,
    description,
    lines,
):
    """Create and post a journal entry using the existing ledger service."""

    entry = create_draft_entry(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
        reference=reference,
        entry_date=entry_date,
        description=description,
        lines=lines,
    )

    post_entry(session, entry_id=entry.id)

    return entry


def test_general_ledger_calculates_opening_and_closing_balances(
    session,
    accounting_setup,
):
    setup = accounting_setup

    # Before January: debit Cash by 1,000.
    _create_and_post_entry(
        session,
        setup,
        reference="GL-001",
        entry_date=date(2026, 1, 2),
        description="Initial cash funding",
        lines=[
            {
                "account_id": setup["cash"].id,
                "debit": Decimal("1000.0000"),
                "credit": Decimal("0.0000"),
            },
            {
                "account_id": setup["revenue"].id,
                "debit": Decimal("0.0000"),
                "credit": Decimal("1000.0000"),
            },
        ],
    )

    report = build_general_ledger(
        session,
        organization_id=setup["organization"].id,
        account_id=setup["cash"].id,
        start_date=date(2026, 1, 3),
        end_date=date(2026, 1, 31),
    )

    assert report.opening_balance == Decimal("1000.0000")
    assert report.total_debits == Decimal("0.0000")
    assert report.total_credits == Decimal("0.0000")
    assert report.closing_balance == Decimal("1000.0000")
    assert report.rows == ()


def test_general_ledger_calculates_running_balance(
    session,
    accounting_setup,
):
    setup = accounting_setup

    _create_and_post_entry(
        session,
        setup,
        reference="GL-002",
        entry_date=date(2026, 1, 5),
        description="Cash sale",
        lines=[
            {
                "account_id": setup["cash"].id,
                "debit": Decimal("500.0000"),
                "credit": Decimal("0.0000"),
            },
            {
                "account_id": setup["revenue"].id,
                "debit": Decimal("0.0000"),
                "credit": Decimal("500.0000"),
            },
        ],
    )

    _create_and_post_entry(
        session,
        setup,
        reference="GL-003",
        entry_date=date(2026, 1, 8),
        description="Cash expense",
        lines=[
            {
                "account_id": setup["expense"].id,
                "debit": Decimal("200.0000"),
                "credit": Decimal("0.0000"),
            },
            {
                "account_id": setup["cash"].id,
                "debit": Decimal("0.0000"),
                "credit": Decimal("200.0000"),
            },
        ],
    )

    report = build_general_ledger(
        session,
        organization_id=setup["organization"].id,
        account_id=setup["cash"].id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
    )

    assert len(report.rows) == 2
    assert report.rows[0].running_balance == Decimal("500.0000")
    assert report.rows[1].running_balance == Decimal("300.0000")
    assert report.total_debits == Decimal("500.0000")
    assert report.total_credits == Decimal("200.0000")
    assert report.closing_balance == Decimal("300.0000")


def test_general_ledger_excludes_transactions_outside_date_range(
    session,
    accounting_setup,
):
    setup = accounting_setup

    _create_and_post_entry(
        session,
        setup,
        reference="GL-004",
        entry_date=date(2026, 1, 5),
        description="January cash sale",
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

    _create_and_post_entry(
        session,
        setup,
        reference="GL-005",
        entry_date=date(2026, 2, 5),
        description="February cash sale",
        lines=[
            {
                "account_id": setup["cash"].id,
                "debit": Decimal("300.0000"),
                "credit": Decimal("0.0000"),
            },
            {
                "account_id": setup["revenue"].id,
                "debit": Decimal("0.0000"),
                "credit": Decimal("300.0000"),
            },
        ],
    )

    report = build_general_ledger(
        session,
        organization_id=setup["organization"].id,
        account_id=setup["cash"].id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
    )

    assert len(report.rows) == 1
    assert report.rows[0].reference == "GL-004"
    assert report.closing_balance == Decimal("100.0000")


def test_general_ledger_excludes_draft_entries(
    session,
    accounting_setup,
):
    setup = accounting_setup

    create_draft_entry(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
        reference="GL-DRAFT",
        entry_date=date(2026, 1, 10),
        description="Unposted cash sale",
        lines=[
            {
                "account_id": setup["cash"].id,
                "debit": Decimal("900.0000"),
                "credit": Decimal("0.0000"),
            },
            {
                "account_id": setup["revenue"].id,
                "debit": Decimal("0.0000"),
                "credit": Decimal("900.0000"),
            },
        ],
    )

    report = build_general_ledger(
        session,
        organization_id=setup["organization"].id,
        account_id=setup["cash"].id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
    )

    assert report.rows == ()
    assert report.closing_balance == Decimal("0.0000")


def test_general_ledger_rejects_another_organizations_account(
    session,
    accounting_setup,
):
    setup = accounting_setup

    with pytest.raises(
        GeneralLedgerError,
        match="another organization",
    ):
        build_general_ledger(
            session,
            organization_id=setup["organization"].id,
            account_id=uuid4(),
            start_date=date(2026, 1, 1),
            end_date=date(2026, 1, 31),
        )


def test_general_ledger_rejects_invalid_date_range(
    session,
    accounting_setup,
):
    setup = accounting_setup

    with pytest.raises(
        GeneralLedgerError,
        match="start date cannot be after",
    ):
        build_general_ledger(
            session,
            organization_id=setup["organization"].id,
            account_id=setup["cash"].id,
            start_date=date(2026, 2, 1),
            end_date=date(2026, 1, 1),
        )


def test_general_ledger_includes_reversal_entries(
    session,
    accounting_setup,
):
    from app.service.reversal import reverse_posted_entry

    setup = accounting_setup

    original = _create_and_post_entry(
        session,
        setup,
        reference="GL-REV-001",
        entry_date=date(2026, 1, 10),
        description="Original cash sale",
        lines=[
            {
                "account_id": setup["cash"].id,
                "debit": Decimal("500.0000"),
                "credit": Decimal("0.0000"),
            },
            {
                "account_id": setup["revenue"].id,
                "debit": Decimal("0.0000"),
                "credit": Decimal("500.0000"),
            },
        ],
    )

    reversal = reverse_posted_entry(
        session,
        organization_id=setup["organization"].id,
        original_entry_id=original.id,
        reversal_period_id=setup["period"].id,
        reversal_date=date(2026, 1, 15),
        reversal_reference="GL-REV-002",
    )

    report = build_general_ledger(
        session,
        organization_id=setup["organization"].id,
        account_id=setup["cash"].id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
    )

    assert len(report.rows) == 2

    assert report.rows[0].debit == Decimal("500.0000")
    assert report.rows[0].running_balance == Decimal("500.0000")

    assert report.rows[1].credit == Decimal("500.0000")
    assert report.rows[1].running_balance == Decimal("0.0000")

    assert report.total_debits == Decimal("500.0000")
    assert report.total_credits == Decimal("500.0000")
    assert report.closing_balance == Decimal("0.0000")
    
    
def test_general_ledger_calculates_credit_balance(
    session,
    accounting_setup,
):
    setup = accounting_setup

    _create_and_post_entry(
        session,
        setup,
        reference="GL-CREDIT-001",
        entry_date=date(2026, 1, 10),
        description="Cash sale",
        lines=[
            {
                "account_id": setup["cash"].id,
                "debit": Decimal("500.0000"),
                "credit": Decimal("0.0000"),
            },
            {
                "account_id": setup["revenue"].id,
                "debit": Decimal("0.0000"),
                "credit": Decimal("500.0000"),
            },
        ],
    )

    report = build_general_ledger(
        session,
        organization_id=setup["organization"].id,
        account_id=setup["revenue"].id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
    )

    assert len(report.rows) == 1

    assert report.rows[0].running_balance == Decimal("-500.0000")
    assert report.rows[0].balance_side == "credit"

    assert report.total_debits == Decimal("0.0000")
    assert report.total_credits == Decimal("500.0000")

    assert report.closing_balance == Decimal("-500.0000")
    
    
def test_general_ledger_orders_same_day_transactions(
    session,
    accounting_setup,
):
    setup = accounting_setup

    _create_and_post_entry(
        session,
        setup,
        reference="GL-SAME-001",
        entry_date=date(2026, 1, 10),
        description="First cash sale",
        lines=[
            {
                "account_id": setup["cash"].id,
                "debit": Decimal("500.0000"),
                "credit": Decimal("0.0000"),
            },
            {
                "account_id": setup["revenue"].id,
                "debit": Decimal("0.0000"),
                "credit": Decimal("500.0000"),
            },
        ],
    )

    _create_and_post_entry(
        session,
        setup,
        reference="GL-SAME-002",
        entry_date=date(2026, 1, 10),
        description="Second cash sale",
        lines=[
            {
                "account_id": setup["cash"].id,
                "debit": Decimal("300.0000"),
                "credit": Decimal("0.0000"),
            },
            {
                "account_id": setup["revenue"].id,
                "debit": Decimal("0.0000"),
                "credit": Decimal("300.0000"),
            },
        ],
    )

    _create_and_post_entry(
        session,
        setup,
        reference="GL-SAME-003",
        entry_date=date(2026, 1, 10),
        description="Cash expense",
        lines=[
            {
                "account_id": setup["expense"].id,
                "debit": Decimal("200.0000"),
                "credit": Decimal("0.0000"),
            },
            {
                "account_id": setup["cash"].id,
                "debit": Decimal("0.0000"),
                "credit": Decimal("200.0000"),
            },
        ],
    )

    report = build_general_ledger(
        session,
        organization_id=setup["organization"].id,
        account_id=setup["cash"].id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
    )

    assert len(report.rows) == 3

    assert [
        row.reference for row in report.rows
    ] == [
        "GL-SAME-001",
        "GL-SAME-002",
        "GL-SAME-003",
    ]

    assert [
        row.running_balance for row in report.rows
    ] == [
        Decimal("500.0000"),
        Decimal("800.0000"),
        Decimal("600.0000"),
    ]

    assert report.closing_balance == Decimal("600.0000")
    

def test_general_ledger_orders_same_day_transactions(
    session,
    accounting_setup,
):
    setup = accounting_setup

    _create_and_post_entry(
        session,
        setup,
        reference="GL-SAME-001",
        entry_date=date(2026, 1, 10),
        description="First cash sale",
        lines=[
            {
                "account_id": setup["cash"].id,
                "debit": Decimal("500.0000"),
                "credit": Decimal("0.0000"),
            },
            {
                "account_id": setup["revenue"].id,
                "debit": Decimal("0.0000"),
                "credit": Decimal("500.0000"),
            },
        ],
    )

    _create_and_post_entry(
        session,
        setup,
        reference="GL-SAME-002",
        entry_date=date(2026, 1, 10),
        description="Second cash sale",
        lines=[
            {
                "account_id": setup["cash"].id,
                "debit": Decimal("300.0000"),
                "credit": Decimal("0.0000"),
            },
            {
                "account_id": setup["revenue"].id,
                "debit": Decimal("0.0000"),
                "credit": Decimal("300.0000"),
            },
        ],
    )

    _create_and_post_entry(
        session,
        setup,
        reference="GL-SAME-003",
        entry_date=date(2026, 1, 10),
        description="Cash expense",
        lines=[
            {
                "account_id": setup["expense"].id,
                "debit": Decimal("200.0000"),
                "credit": Decimal("0.0000"),
            },
            {
                "account_id": setup["cash"].id,
                "debit": Decimal("0.0000"),
                "credit": Decimal("200.0000"),
            },
        ],
    )

    report = build_general_ledger(
        session,
        organization_id=setup["organization"].id,
        account_id=setup["cash"].id,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 31),
    )

    assert len(report.rows) == 3

    assert [
        row.reference for row in report.rows
    ] == [
        "GL-SAME-001",
        "GL-SAME-002",
        "GL-SAME-003",
    ]

    assert [
        row.running_balance for row in report.rows
    ] == [
        Decimal("500.0000"),
        Decimal("800.0000"),
        Decimal("600.0000"),
    ]

    assert report.closing_balance == Decimal("600.0000")
    