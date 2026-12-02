
from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.accounting import (
    JournalEntry,
    Organization,
)
from app.models.transaction_candidate import TransactionCandidate
from app.service.ledger import (
    LedgerError,
    create_draft_entry,
)


class TransactionJournalError(ValueError):
    """Raised when a candidate cannot be converted into a journal entry."""


class DuplicateJournalEntryError(TransactionJournalError):
    """Raised when a candidate already has a journal entry."""


def _validate_candidate_issues(issues: object) -> None:
    """
    Fail closed when validation data is malformed.

    Blocking conditions:
    - Any issue with severity 'error'.
    - Any possible_duplicate issue, even without a severity field.
    - Any malformed issue record.
    """
    if issues is None:
        issues = []

    if not isinstance(issues, list):
        raise TransactionJournalError(
            "Transaction validation data has an invalid format."
        )

    blocking_issues = []

    for index, issue in enumerate(issues, start=1):
        if not isinstance(issue, dict):
            raise TransactionJournalError(
                f"Transaction validation issue {index} has an invalid format."
            )

        code = issue.get("code")

        if not isinstance(code, str) or not code.strip():
            raise TransactionJournalError(
                f"Transaction validation issue {index} has an invalid code."
            )

        code = code.strip().lower()

        # Possible duplicates are always blocking, even without severity.
        if code == "possible_duplicate":
            blocking_issues.append(issue)
            continue

        severity = issue.get("severity")

        if not isinstance(severity, str):
            raise TransactionJournalError(
                f"Transaction validation issue {index} has an invalid severity."
            )

        severity = severity.strip().lower()

        if severity not in {"error", "warning"}:
            raise TransactionJournalError(
                f"Transaction validation issue {index} has an invalid severity."
            )

        if severity == "error":
            blocking_issues.append(issue)

    if blocking_issues:
        descriptions = []

        for issue in blocking_issues:
            message = issue.get("message")
            code = issue.get("code")

            if isinstance(message, str) and message.strip():
                descriptions.append(message.strip())
            else:
                descriptions.append(str(code or "Unknown issue"))

        raise TransactionJournalError(
            "Transaction has blocking validation issues: "
            + "; ".join(descriptions)
        )


def _validate_amount(value: object) -> Decimal:
    """Validate a candidate amount without using floating-point arithmetic."""
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise TransactionJournalError(
            "Transaction amount is invalid."
        ) from exc

    if not amount.is_finite() or amount <= 0:
        raise TransactionJournalError(
            "Transaction amount must be a positive finite number."
        )

    return amount


def create_draft_from_candidate(
    session: Session,
    *,
    candidate_id: UUID,
    organization_id: UUID,
    period_id: UUID,
    debit_account_id: UUID,
    credit_account_id: UUID,
    is_simulated: bool = False
) -> JournalEntry:
    """
    Convert an approved transaction candidate into a balanced draft.

    This function flushes but never commits.
    The API caller controls commit and rollback.
    """

    # 1. Lock and load the candidate within the organization.
    candidate = session.scalar(
        select(TransactionCandidate)
        .where(
            TransactionCandidate.id == candidate_id,
            TransactionCandidate.organization_id == organization_id,
        )
        .with_for_update()
    )

    if candidate is None:
        raise TransactionJournalError(
            "Transaction candidate not found."
        )

    # 2. Only approved candidates can be converted.
    if candidate.review_status != "approved" and not is_simulated:
       raise TransactionJournalError(
          "Only approved transaction candidates can create normal journal entries."
    )

    # 3. Prevent duplicate journal entries.
    existing_entry = session.scalar(
        select(JournalEntry.id).where(
            JournalEntry.organization_id == organization_id,
            JournalEntry.source_transaction_candidate_id == candidate_id,
        )
    )

    if existing_entry is not None:
        raise DuplicateJournalEntryError(
            "A journal entry already exists for this transaction candidate."
        )

    # 4. Check organization and functional currency.
    organization = session.scalar(
        select(Organization).where(
            Organization.id == organization_id
        )
    )

    if organization is None:
        raise TransactionJournalError(
            "Organization not found."
        )

    if not isinstance(candidate.currency, str) or not candidate.currency.strip():
        raise TransactionJournalError(
            "Transaction currency is missing or invalid."
        )

    functional_currency = organization.functional_currency

    if (
        not isinstance(functional_currency, str)
        or not functional_currency.strip()
    ):
        raise TransactionJournalError(
            "Organization functional currency is missing or invalid."
        )

    candidate_currency = candidate.currency.strip().upper()
    functional_currency = functional_currency.strip().upper()

    if candidate_currency != functional_currency:
        raise TransactionJournalError(
            f"Transaction currency {candidate_currency} does not match "
            f"organization functional currency {functional_currency}. "
            "Foreign currency conversion is not supported yet."
        )

    # 5. Check required candidate data.
    if candidate.transaction_date is None:
        raise TransactionJournalError(
            "Transaction date is required before journal creation."
        )

    if (
        not isinstance(candidate.description, str)
        or not candidate.description.strip()
    ):
        raise TransactionJournalError(
            "Transaction description is required."
        )

    if candidate.amount is None:
        raise TransactionJournalError(
            "Transaction amount is missing."
        )

    amount = _validate_amount(candidate.amount)

    description = candidate.description.strip()

    # 6. Block errors, possible duplicates and malformed validation data.
    _validate_candidate_issues(candidate.validation_issues)

    # 7. Validate account identifiers and ensure accounts are different.
    if not isinstance(debit_account_id, UUID):
        raise TransactionJournalError(
            "Debit account ID is invalid."
        )

    if not isinstance(credit_account_id, UUID):
        raise TransactionJournalError(
            "Credit account ID is invalid."
        )

    if debit_account_id == credit_account_id:
        raise TransactionJournalError(
            "Debit and credit accounts must be different."
        )

    # 8. Build a deterministic reference.
    reference = f"SIM-TC-{candidate.id}" if is_simulated else f"TC-{candidate.id}"

    # 9. Create a balanced draft through the existing ledger service.
    # Direction is deliberately NOT used to choose accounting accounts.
    try:
        entry = create_draft_entry(
            session,
            organization_id=organization_id,
            period_id=period_id,
            reference=reference,
            entry_date=candidate.transaction_date,
            description=description,
            source_document_id=None if is_simulated else candidate.source_document_id,
            source_transaction_candidate_id=None if is_simulated else candidate.id,
            is_simulated=is_simulated,
            lines=[
                {
                    "account_id": debit_account_id,
                    "debit": amount,
                    "credit": Decimal("0"),
                    "description": description,
                },
                {
                    "account_id": credit_account_id,
                    "debit": Decimal("0"),
                    "credit": amount,
                    "description": description,
                },
            ],
        )
    except LedgerError as exc:
        raise TransactionJournalError(str(exc)) from exc

    return entry
