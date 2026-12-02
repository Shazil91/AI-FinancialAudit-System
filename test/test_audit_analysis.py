
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from datetime import date, datetime, timezone
from app.service.audit_analysis import (
    AuditAnalysisError,
    analyze_accounting_period,
)


ORG_ID = uuid4()
PERIOD_ID = uuid4()


def make_account(
    *,
    active=True,
    cash_equivalent=False,
    cash_flow_category="operating",
    account_type="expense",
):
    return SimpleNamespace(
        id=uuid4(),
        code="6000",
        name="Operating Expense",
        account_type=account_type,
        is_active=active,
        is_cash_equivalent=cash_equivalent,
        cash_flow_category=cash_flow_category,
    )


def make_line(account, debit="100", credit="0"):
    return SimpleNamespace(
        account=account,
        debit=Decimal(debit),
        credit=Decimal(credit),
    )


def make_entry(
    *,
    status="posted",
    reference="JE-001",
    lines=None,
    source_document_id=None,
    entry_date=date(2025, 6, 15),
    created_at=None,

):
    return SimpleNamespace(
        id=uuid4(),
        organization_id=ORG_ID,
        period_id=PERIOD_ID,
        reference=reference,
        entry_date=entry_date,
        description="Test journal entry",
        status=status,
        source_document_id=source_document_id,
        lines=lines or [],
        created_at=created_at or datetime.combine(
           entry_date,
           datetime.min.time(),
           tzinfo=timezone.utc,
        ),
    )


def make_session(entries, period_exists=True):
    session = MagicMock()

    if period_exists:
        session.scalar.return_value = SimpleNamespace(
            id=PERIOD_ID,
            organization_id=ORG_ID,
            start_date=date(2025, 1, 1),
            end_date=date(2025, 12, 31),
        )
    else:
        session.scalar.return_value = None

    session.scalars.return_value.all.return_value = entries
    return session


def run_analysis(entries):
    session = make_session(entries)
    return analyze_accounting_period(
        session,
        organization_id=ORG_ID,
        period_id=PERIOD_ID,
    )


def test_balanced_entry_does_not_create_unbalanced_finding():
    account = make_account()
    entry = make_entry(
        lines=[
            make_line(account, debit="100", credit="0"),
            make_line(account, debit="0", credit="100"),
        ]
    )

    result = run_analysis([entry])

    assert not any(
        finding.check_name == "unbalanced_journal_entry"
        for finding in result.findings
    )


def test_unbalanced_posted_entry_creates_high_finding():
    account = make_account()
    entry = make_entry(
        lines=[
            make_line(account, debit="100", credit="0"),
            make_line(account, debit="0", credit="80"),
        ]
    )

    result = run_analysis([entry])

    finding = next(
        item for item in result.findings
        if item.check_name == "unbalanced_journal_entry"
    )

    assert finding.severity == "high"
    assert finding.evidence["total_debits"] == "100"
    assert finding.evidence["total_credits"] == "80"
    assert finding.evidence["reference"] == "JE-001"


def test_draft_entry_creates_unposted_finding():
    account = make_account()
    entry = make_entry(
        status="draft",
        lines=[make_line(account)],
    )

    result = run_analysis([entry])

    assert any(
        finding.check_name == "unposted_journal_entry"
        for finding in result.findings
    )


def test_inactive_account_creates_finding():
    inactive_account = make_account(active=False)
    entry = make_entry(
        lines=[
            make_line(inactive_account, debit="100"),
            make_line(inactive_account, debit="0", credit="100"),
        ]
    )

    result = run_analysis([entry])

    assert any(
        finding.check_name == "inactive_account_used"
        for finding in result.findings
    )


def test_missing_cash_flow_category_creates_finding():
    account = make_account(cash_flow_category=None)
    entry = make_entry(
        lines=[
            make_line(account, debit="100"),
            make_line(account, debit="0", credit="100"),
        ]
    )

    result = run_analysis([entry])

    assert any(
        finding.check_name == "missing_cash_flow_classification"
        for finding in result.findings
    )


def test_cash_equivalent_account_is_not_flagged_for_category():
    account = make_account(
        cash_equivalent=True,
        cash_flow_category=None,
        account_type="asset",
    )
    entry = make_entry(
        lines=[
            make_line(account, debit="100"),
            make_line(account, debit="0", credit="100"),
        ]
    )

    result = run_analysis([entry])

    assert not any(
        finding.check_name == "missing_cash_flow_classification"
        for finding in result.findings
    )


def test_empty_posted_entry_creates_finding():
    entry = make_entry(lines=[])

    result = run_analysis([entry])

    assert any(
        finding.check_name == "empty_journal_entry"
        for finding in result.findings
    )


def test_large_transaction_screening_uses_period_median():
    account = make_account()
    entries = []

    for index, amount in enumerate(["100", "100", "100", "100", "100", "500"]):
        entries.append(
            make_entry(
                reference=f"JE-{index + 1:03}",
                lines=[
                    make_line(account, debit=amount),
                    make_line(account, debit="0", credit=amount),
                ],
            )
        )

    result = run_analysis(entries)

    large_findings = [
        item for item in result.findings
        if item.check_name == "unusually_large_transaction"
    ]

    assert len(large_findings) == 1
    assert large_findings[0].evidence["transaction_amount"] == "500"


def test_missing_period_raises_audit_analysis_error():
    session = make_session([], period_exists=False)

    with pytest.raises(AuditAnalysisError):
        analyze_accounting_period(
            session,
            organization_id=ORG_ID,
            period_id=PERIOD_ID,
        )

def test_duplicate_posted_references_create_finding():
    account = make_account()
    entries = [
        make_entry(
            reference="INV-100",
            lines=[
                make_line(account, debit="100"),
                make_line(account, debit="0", credit="100"),
            ],
        ),
        make_entry(
            reference="INV-100",
            lines=[
                make_line(account, debit="100"),
                make_line(account, debit="0", credit="100"),
            ],
        ),
    ]

    result = run_analysis(entries)

    assert any(
        finding.check_name == "duplicate_journal_reference"
        for finding in result.findings
    )


def test_weekend_posted_entry_creates_low_finding():
    account = make_account()
    entry = make_entry(
        entry_date=date(2025, 6, 15),  # Sunday
        lines=[
            make_line(account, debit="100"),
            make_line(account, debit="0", credit="100"),
        ],
    )

    result = run_analysis([entry])

    finding = next(
        item for item in result.findings
        if item.check_name == "weekend_journal_entry"
    )

    assert finding.severity == "low"


def test_posted_entry_without_source_document_creates_finding():
    account = make_account()
    entry = make_entry(
        source_document_id=None,
        lines=[
            make_line(account, debit="100"),
            make_line(account, debit="0", credit="100"),
        ],
    )

    result = run_analysis([entry])

    finding = next(
        item for item in result.findings
        if item.check_name == "missing_source_document"
    )

    assert finding.severity == "low"


def test_posted_entry_with_source_document_is_not_flagged():
    account = make_account()
    entry = make_entry(
        source_document_id=uuid4(),
        lines=[
            make_line(account, debit="100"),
            make_line(account, debit="0", credit="100"),
        ],
    )

    result = run_analysis([entry])

    assert not any(
        finding.check_name == "missing_source_document"
        for finding in result.findings
    )
    
def test_entry_created_more_than_30_days_later_creates_finding():
    account = make_account()
    entry = make_entry(
        entry_date=date(2025, 6, 15),
        created_at=datetime(2025, 7, 20, tzinfo=timezone.utc),
        lines=[
            make_line(account, debit="100"),
            make_line(account, debit="0", credit="100"),
        ],
    )

    result = run_analysis([entry])

    finding = next(
        item for item in result.findings
        if item.check_name == "late_created_journal_entry"
    )

    assert finding.severity == "medium"
    assert finding.evidence["days_after_entry_date"] == 35


def test_entry_created_within_30_days_is_not_flagged():
    account = make_account()
    entry = make_entry(
        entry_date=date(2025, 6, 15),
        created_at=datetime(2025, 7, 15, tzinfo=timezone.utc),
        lines=[
            make_line(account, debit="100"),
            make_line(account, debit="0", credit="100"),
        ],
    )

    result = run_analysis([entry])

    assert not any(
        finding.check_name == "late_created_journal_entry"
        for finding in result.findings
    )