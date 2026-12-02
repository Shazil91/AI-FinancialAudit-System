
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.accounting import (
    AccountingPeriod,
    JournalEntry,
    JournalLine,
)
from app.service.ledger import create_draft_entry, post_entry


class ReversalError(ValueError):
    """Raised when a journal entry cannot be reversed."""


def reverse_posted_entry(
    session: Session,
    *,
    organization_id: UUID,
    original_entry_id: UUID,
    reversal_period_id: UUID,
    reversal_date: date,
    reversal_reference: str,
    description: str | None = None,
) -> JournalEntry:
    """
    Reverse a posted journal entry by creating and posting
    a new entry with every debit and credit swapped.

    The original entry remains posted and unchanged.
    """

    # 1. Find the original entry within this organization.
    original = session.scalar(
        select(JournalEntry).where(
            JournalEntry.id == original_entry_id,
            JournalEntry.organization_id == organization_id,
        )
    )

    if original is None:
        raise ReversalError(
            "The original journal entry does not exist "
            "or belongs to another organization."
        )

    # 2. Only ordinary posted entries can be reversed.
    if original.status != "posted":
        raise ReversalError(
            "Only a posted journal entry can be reversed."
        )

    if original.reversal_of_entry_id is not None:
        raise ReversalError(
            "A reversal entry cannot itself be reversed "
            "by this service."
        )

    # 3. Check whether a reversal already exists.
    existing_reversal = session.scalar(
        select(JournalEntry.id).where(
            JournalEntry.organization_id == organization_id,
            JournalEntry.reversal_of_entry_id == original.id,
        )
    )

    if existing_reversal is not None:
        raise ReversalError(
            "This journal entry has already been reversed."
        )

    # 4. Validate the period for the reversal.
    period = session.scalar(
        select(AccountingPeriod).where(
            AccountingPeriod.id == reversal_period_id,
            AccountingPeriod.organization_id == organization_id,
        )
    )

    if period is None:
        raise ReversalError(
            "The reversal accounting period does not exist "
            "or belongs to another organization."
        )

    if period.is_closed:
        raise ReversalError(
            "Cannot reverse an entry into a closed accounting period."
        )

    if not (period.start_date <= reversal_date <= period.end_date):
        raise ReversalError(
            "The reversal date must fall within the reversal "
            "accounting period."
        )

    if not reversal_reference.strip():
        raise ReversalError(
            "A reversal reference is required."
        )

    # 5. Load the original journal lines in their original order.
    original_lines = session.scalars(
        select(JournalLine)
        .where(JournalLine.entry_id == original.id)
        .order_by(JournalLine.line_no)
    ).all()

    if not original_lines:
        raise ReversalError(
            "The original journal entry has no lines to reverse."
        )

    # 6. Swap every debit and credit.
    reversal_lines = [
        {
            "account_id": line.account_id,
            "debit": line.credit,
            "credit": line.debit,
            "description": (
                f"Reversal: {line.description}"
                if line.description
                else f"Reversal of {original.reference}"
            ),
        }
        for line in original_lines
    ]

    reversal_description = (
        description
        or f"Reversal of journal entry {original.reference}"
    )

    # Use a savepoint so a failure during creation or posting
    # does not leave a partially created reversal in the session.
    with session.begin_nested():
        reversal = create_draft_entry(
            session,
            organization_id=organization_id,
            period_id=reversal_period_id,
            reference=reversal_reference,
            entry_date=reversal_date,
            description=reversal_description,
            lines=reversal_lines,
        )

        # Link the reversal to the original entry.
        reversal.reversal_of_entry_id = original.id
        session.flush()

        # Reuse the ledger's existing posting validations.
        post_entry(session, entry_id=reversal.id)

    return reversal
