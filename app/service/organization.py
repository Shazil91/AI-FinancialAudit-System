
# app/service/organization.py

from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.accounting import (
    Organization,
    AccountingPeriod,
    JournalEntry,
)


class OrganizationWorkflowError(ValueError):
    """Raised when organization or accounting-period rules are violated."""


def create_organization(
    session: Session,
    *,
    name: str,
    functional_currency: str = "PKR",
) -> Organization:
    """
    Create an organization in PostgreSQL.

    This function flushes the record but does not commit.
    The caller controls the transaction.
    """
    cleaned_name = name.strip()
    cleaned_currency = functional_currency.strip().upper()

    if not cleaned_name:
        raise OrganizationWorkflowError(
            "Organization name cannot be empty."
        )

    if len(cleaned_currency) != 3:
        raise OrganizationWorkflowError(
            "Functional currency must be a 3-letter currency code."
        )

    organization = Organization(
        name=cleaned_name,
        functional_currency=cleaned_currency,
    )

    session.add(organization)
    session.flush()

    return organization


def get_organization(
    session: Session,
    *,
    organization_id: UUID,
) -> Organization | None:
    """Retrieve one organization by its ID."""
    return session.get(Organization, organization_id)


def list_organizations(
    session: Session,
) -> list[Organization]:
    """Retrieve organizations ordered by name."""
    return session.scalars(
        select(Organization).order_by(Organization.name)
    ).all()


def create_accounting_period(
    session: Session,
    *,
    organization_id: UUID,
    name: str,
    start_date: date,
    end_date: date,
) -> AccountingPeriod:
    """
    Create an accounting period for an existing organization.

    Rejects periods that overlap existing periods belonging to
    the same organization.

    This function flushes the record but does not commit.
    The caller controls the transaction.
    """
    cleaned_name = name.strip()

    if not cleaned_name:
        raise OrganizationWorkflowError(
            "Accounting period name cannot be empty."
        )

    if start_date > end_date:
        raise OrganizationWorkflowError(
            "Accounting period start date must be on or before its end date."
        )

    organization = session.get(Organization, organization_id)

    if organization is None:
        raise OrganizationWorkflowError(
            "Cannot create an accounting period: organization not found."
        )

    # Reject duplicate or partially overlapping date ranges.
    # Consecutive periods are allowed.
    overlapping_period = session.scalar(
        select(AccountingPeriod)
        .where(
            AccountingPeriod.organization_id == organization.id,
            AccountingPeriod.start_date <= end_date,
            AccountingPeriod.end_date >= start_date,
        )
        .limit(1)
    )

    if overlapping_period is not None:
        raise OrganizationWorkflowError(
            "Accounting period overlaps with an existing period "
            f"('{overlapping_period.name}')."
        )

    period = AccountingPeriod(
        organization_id=organization.id,
        name=cleaned_name,
        start_date=start_date,
        end_date=end_date,
        is_closed=False,
    )

    session.add(period)
    session.flush()

    return period


def get_accounting_period(
    session: Session,
    *,
    organization_id: UUID,
    period_id: UUID,
) -> AccountingPeriod | None:
    """
    Retrieve a period only when it belongs to the specified organization.
    """
    return session.scalar(
        select(AccountingPeriod).where(
            AccountingPeriod.id == period_id,
            AccountingPeriod.organization_id == organization_id,
        )
    )


def list_accounting_periods(
    session: Session,
    *,
    organization_id: UUID,
) -> list[AccountingPeriod]:
    """Retrieve all periods belonging to one organization."""
    return session.scalars(
        select(AccountingPeriod)
        .where(AccountingPeriod.organization_id == organization_id)
        .order_by(AccountingPeriod.start_date)
    ).all()


def close_accounting_period(
    session: Session,
    *,
    organization_id: UUID,
    period_id: UUID,
) -> AccountingPeriod:
    """
    Close an accounting period safely.

    Locks the period row to prevent concurrent journal posting.
    Refuses to close while draft journal entries remain.
    Does not commit.
    """
    period = session.scalar(
        select(AccountingPeriod)
        .where(
            AccountingPeriod.id == period_id,
            AccountingPeriod.organization_id == organization_id,
        )
        .with_for_update()
    )

    if period is None:
        raise OrganizationWorkflowError(
            "Accounting period not found in this organization."
        )

    if period.is_closed:
        raise OrganizationWorkflowError(
            "Accounting period is already closed."
        )

    # Draft entries must be resolved before closing.
    draft_entry = session.scalar(
        select(JournalEntry.id)
        .where(
            JournalEntry.organization_id == organization_id,
            JournalEntry.period_id == period_id,
            JournalEntry.status == "draft",
        )
        .limit(1)
    )

    if draft_entry is not None:
        raise OrganizationWorkflowError(
            "Cannot close this period while draft journal entries exist. "
            "Post or otherwise resolve all draft entries first."
        )

    period.is_closed = True
    session.flush()

    return period
