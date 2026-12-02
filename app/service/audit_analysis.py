
"""Deterministic audit checks for posted accounting records.

This service identifies potential issues for human review. It does not
provide an independent audit opinion or certify financial statements.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from statistics import median
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.accounting import (
    AccountingPeriod,
    JournalEntry,
)


ZERO = Decimal("0")
BALANCE_TOLERANCE = Decimal("0.0001")
LATE_ENTRY_THRESHOLD_DAYS = 30


class AuditAnalysisError(Exception):
    """Raised when audit analysis cannot be completed."""


@dataclass(frozen=True)
class AuditFinding:
    finding_id: str
    check_name: str
    severity: str
    title: str
    description: str
    recommendation: str
    evidence: dict[str, Any]


@dataclass(frozen=True)
class AuditAnalysisResult:
    organization_id: UUID
    period_id: UUID
    period_start: Any
    period_end: Any
    entries_reviewed: int
    posted_entries_reviewed: int
    findings: tuple[AuditFinding, ...]
    summary: dict[str, int]


def _finding(
    *,
    finding_id: str,
    check_name: str,
    severity: str,
    title: str,
    description: str,
    recommendation: str,
    evidence: dict[str, Any],
) -> AuditFinding:
    return AuditFinding(
        finding_id=finding_id,
        check_name=check_name,
        severity=severity,
        title=title,
        description=description,
        recommendation=recommendation,
        evidence=evidence,
    )


def analyze_accounting_period(
    session: Session,
    *,
    organization_id: UUID,
    period_id: UUID,
) -> AuditAnalysisResult:
    """Run deterministic audit checks for one organization's period."""

    # 1. Verify that the accounting period belongs to the organization.
    period = session.scalar(
        select(AccountingPeriod).where(
            AccountingPeriod.id == period_id,
            AccountingPeriod.organization_id == organization_id,
        )
    )

    if period is None:
        raise AuditAnalysisError(
            "The requested accounting period was not found."
        )

    # 2. Retrieve journal entries belonging to this organization and period.
    entries = list(
        session.scalars(
            select(JournalEntry)
            .where(
                JournalEntry.organization_id == organization_id,
                JournalEntry.period_id == period_id,
                JournalEntry.is_simulated.is_(False),
                JournalEntry.entry_date >= period.start_date,
                JournalEntry.entry_date <= period.end_date,
            )
            .order_by(
                JournalEntry.entry_date,
                JournalEntry.reference,
            )
        ).all()
    )

    findings: list[AuditFinding] = []

    posted_entries = [
        entry for entry in entries
        if entry.status == "posted"
    ]

    # 3. Duplicate journal reference detection.
    reference_counts: dict[str, int] = {}

    for entry in posted_entries:
        normalized_reference = (
            str(entry.reference).strip().casefold()
            if entry.reference
            else ""
        )

        if normalized_reference:
            reference_counts[normalized_reference] = (
                reference_counts.get(normalized_reference, 0) + 1
            )

    for entry in posted_entries:
        normalized_reference = (
            str(entry.reference).strip().casefold()
            if entry.reference
            else ""
        )

        if not normalized_reference:
            continue

        duplicate_count = reference_counts[normalized_reference]

        if duplicate_count > 1:
            findings.append(
                _finding(
                    finding_id=f"duplicate-reference-{entry.id}",
                    check_name="duplicate_journal_reference",
                    severity="medium",
                    title="Duplicate journal entry reference found",
                    description=(
                        f"Reference {entry.reference} appears "
                        f"{duplicate_count} times in this accounting period."
                    ),
                    recommendation=(
                        "Check whether these entries represent separate "
                        "transactions or an accidental duplicate posting."
                    ),
                    evidence={
                        "journal_entry_id": str(entry.id),
                        "reference": entry.reference,
                        "duplicate_count": duplicate_count,
                        "entry_date": entry.entry_date.isoformat(),
                    },
                )
            )

    # 4. Weekend transaction detection.
    for entry in posted_entries:
        if entry.entry_date.weekday() >= 5:
            findings.append(
                _finding(
                    finding_id=f"weekend-entry-{entry.id}",
                    check_name="weekend_journal_entry",
                    severity="low",
                    title="Journal entry dated on a weekend",
                    description=(
                        f"Journal entry {entry.reference} is dated "
                        f"{entry.entry_date.isoformat()}, which falls "
                        "on a weekend."
                    ),
                    recommendation=(
                        "Confirm whether the weekend posting date is "
                        "appropriate and supported by business records."
                    ),
                    evidence={
                        "journal_entry_id": str(entry.id),
                        "reference": entry.reference,
                        "entry_date": entry.entry_date.isoformat(),
                        "weekday": entry.entry_date.strftime("%A"),
                    },
                )
            )

    # 5. Missing source documentation detection.
    for entry in posted_entries:
        if entry.source_document_id is None:
            findings.append(
                _finding(
                    finding_id=f"missing-source-document-{entry.id}",
                    check_name="missing_source_document",
                    severity="low",
                    title="Posted entry has no linked source document",
                    description=(
                        f"Journal entry {entry.reference} has no linked "
                        "source document in the system."
                    ),
                    recommendation=(
                        "Review the entry and attach supporting "
                        "documentation where applicable. Manual adjustments "
                        "may have valid alternative evidence."
                    ),
                    evidence={
                        "journal_entry_id": str(entry.id),
                        "reference": entry.reference,
                        "entry_date": entry.entry_date.isoformat(),
                        "source_document_id": None,
                    },
                )
            )

    # 6. Late-created journal entry detection.
    # This identifies potential backdating for review; it does not prove it.
    for entry in posted_entries:
        created_at = getattr(entry, "created_at", None)

        if created_at is None:
            continue

        if not isinstance(created_at, date):
            continue

        created_date = created_at.date()

        days_after_entry_date = (
            created_date - entry.entry_date
        ).days

        if days_after_entry_date > LATE_ENTRY_THRESHOLD_DAYS:
            findings.append(
                _finding(
                    finding_id=f"late-created-entry-{entry.id}",
                    check_name="late_created_journal_entry",
                    severity="medium",
                    title="Journal entry created significantly late",
                    description=(
                        f"Journal entry {entry.reference} was created "
                        f"{days_after_entry_date} days after its "
                        "accounting date."
                    ),
                    recommendation=(
                        "Review the posting history, supporting evidence, "
                        "and reason for the delay."
                    ),
                    evidence={
                        "journal_entry_id": str(entry.id),
                        "reference": entry.reference,
                        "entry_date": entry.entry_date.isoformat(),
                        "created_at": created_at.isoformat(),
                        "days_after_entry_date": days_after_entry_date,
                        "threshold_days": LATE_ENTRY_THRESHOLD_DAYS,
                    },
                )
            )

    # 7. Posted journal entry balance and empty-entry checks.
    posted_entry_amounts: list[tuple[JournalEntry, Decimal]] = []

    for entry in posted_entries:
        lines = list(entry.lines)

        total_debits = sum(
            (Decimal(str(line.debit)) for line in lines),
            start=ZERO,
        )

        total_credits = sum(
            (Decimal(str(line.credit)) for line in lines),
            start=ZERO,
        )

        if abs(total_debits - total_credits) > BALANCE_TOLERANCE:
            findings.append(
                _finding(
                    finding_id=f"unbalanced-entry-{entry.id}",
                    check_name="unbalanced_journal_entry",
                    severity="high",
                    title="Posted journal entry is not balanced",
                    description=(
                        f"Journal entry {entry.reference} has total debits "
                        f"of {total_debits} and total credits of "
                        f"{total_credits}."
                    ),
                    recommendation=(
                        "Review the journal entry and correct the debit "
                        "or credit amounts before relying on this record."
                    ),
                    evidence={
                        "journal_entry_id": str(entry.id),
                        "reference": entry.reference,
                        "entry_date": entry.entry_date.isoformat(),
                        "source_document_id": (
                            str(entry.source_document_id)
                            if entry.source_document_id
                            else None
                        ),
                        "total_debits": str(total_debits),
                        "total_credits": str(total_credits),
                        "difference": str(total_debits - total_credits),
                    },
                )
            )

        if not lines:
            findings.append(
                _finding(
                    finding_id=f"empty-entry-{entry.id}",
                    check_name="empty_journal_entry",
                    severity="high",
                    title="Posted journal entry has no lines",
                    description=(
                        f"Posted journal entry {entry.reference} "
                        "does not contain any journal lines."
                    ),
                    recommendation=(
                        "Investigate the entry and determine whether it "
                        "should be corrected or reversed."
                    ),
                    evidence={
                        "journal_entry_id": str(entry.id),
                        "reference": entry.reference,
                        "entry_date": entry.entry_date.isoformat(),
                    },
                )
            )

        posted_entry_amounts.append((entry, total_debits))

    # 8. Draft journal entry detection.
    for entry in entries:
        if entry.status == "draft":
            findings.append(
                _finding(
                    finding_id=f"draft-entry-{entry.id}",
                    check_name="unposted_journal_entry",
                    severity="medium",
                    title="Draft journal entry found in the period",
                    description=(
                        f"Journal entry {entry.reference} is still in draft "
                        "status and is therefore excluded from posted "
                        "accounting activity."
                    ),
                    recommendation=(
                        "Confirm whether the entry should be reviewed and "
                        "posted, or intentionally left as a draft."
                    ),
                    evidence={
                        "journal_entry_id": str(entry.id),
                        "reference": entry.reference,
                        "entry_date": entry.entry_date.isoformat(),
                        "status": entry.status,
                        "source_document_id": (
                            str(entry.source_document_id)
                            if entry.source_document_id
                            else None
                        ),
                    },
                )
            )

    # 9. Inactive account detection.
    checked_inactive_accounts: set[tuple[UUID, UUID]] = set()

    for entry in posted_entries:
        for line in entry.lines:
            account = line.account

            if account is None or account.is_active:
                continue

            evidence_key = (entry.id, account.id)

            if evidence_key in checked_inactive_accounts:
                continue

            checked_inactive_accounts.add(evidence_key)

            findings.append(
                _finding(
                    finding_id=f"inactive-account-{entry.id}-{account.id}",
                    check_name="inactive_account_used",
                    severity="medium",
                    title="Posted entry uses an inactive account",
                    description=(
                        f"Journal entry {entry.reference} uses inactive "
                        f"account {account.code} - {account.name}."
                    ),
                    recommendation=(
                        "Confirm whether this account should remain "
                        "inactive and whether the journal entry is valid."
                    ),
                    evidence={
                        "journal_entry_id": str(entry.id),
                        "reference": entry.reference,
                        "account_id": str(account.id),
                        "account_code": account.code,
                        "account_name": account.name,
                        "source_document_id": (
                            str(entry.source_document_id)
                            if entry.source_document_id
                            else None
                        ),
                    },
                )
            )

    # 10. Missing cash-flow classification detection.
    checked_unclassified_accounts: set[UUID] = set()

    for entry in posted_entries:
        for line in entry.lines:
            account = line.account

            if account is None:
                continue

            if account.is_cash_equivalent:
                continue

            if account.cash_flow_category is not None:
                continue

            if account.id in checked_unclassified_accounts:
                continue

            checked_unclassified_accounts.add(account.id)

            findings.append(
                _finding(
                    finding_id=f"missing-cash-flow-category-{account.id}",
                    check_name="missing_cash_flow_classification",
                    severity="low",
                    title="Account has no cash-flow classification",
                    description=(
                        f"Account {account.code} - {account.name} has "
                        "posted activity but no cash-flow category."
                    ),
                    recommendation=(
                        "Review the account and assign an operating, "
                        "investing, or financing category if appropriate."
                    ),
                    evidence={
                        "account_id": str(account.id),
                        "account_code": account.code,
                        "account_name": account.name,
                        "account_type": account.account_type,
                        "journal_entry_id": str(entry.id),
                        "journal_reference": entry.reference,
                    },
                )
            )

    # 11. Unusually large transaction screening.
    # Uses the period's own median as a screening heuristic.
    amounts = [
        amount
        for _, amount in posted_entry_amounts
        if amount > ZERO
    ]

    if len(amounts) >= 5:
        median_amount = Decimal(str(median(amounts)))

        if median_amount > ZERO:
            threshold = median_amount * Decimal("3")

            for entry, amount in posted_entry_amounts:
                if amount <= threshold:
                    continue

                findings.append(
                    _finding(
                        finding_id=f"large-entry-{entry.id}",
                        check_name="unusually_large_transaction",
                        severity="medium",
                        title="Transaction is unusually large for this period",
                        description=(
                            f"Journal entry {entry.reference} has a debit "
                            f"total of {amount}, which exceeds three times "
                            f"the period median of {median_amount}."
                        ),
                        recommendation=(
                            "Inspect the supporting documentation, business "
                            "purpose, approval, and account allocations."
                        ),
                        evidence={
                            "journal_entry_id": str(entry.id),
                            "reference": entry.reference,
                            "entry_date": entry.entry_date.isoformat(),
                            "transaction_amount": str(amount),
                            "period_median": str(median_amount),
                            "screening_threshold": str(threshold),
                            "source_document_id": (
                                str(entry.source_document_id)
                                if entry.source_document_id
                                else None
                            ),
                        },
                    )
                )

    # 12. Build finding severity summary.
    summary = {
        "total": len(findings),
        "high": sum(
            1 for item in findings
            if item.severity == "high"
        ),
        "medium": sum(
            1 for item in findings
            if item.severity == "medium"
        ),
        "low": sum(
            1 for item in findings
            if item.severity == "low"
        ),
    }

    return AuditAnalysisResult(
        organization_id=organization_id,
        period_id=period_id,
        period_start=period.start_date,
        period_end=period.end_date,
        entries_reviewed=len(entries),
        posted_entries_reviewed=len(posted_entries),
        findings=tuple(findings),
        summary=summary,
    )
