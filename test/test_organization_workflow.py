# test/test_organization_workflow.py
from datetime import date
from uuid import uuid4

import pytest

from app.service.organization import (
    create_organization,
    create_accounting_period,
    get_organization,
    get_accounting_period,
    OrganizationWorkflowError,
)

def test_create_and_retrieve_organization_and_period(session):
    # 1. Create an organization.
    organization = create_organization(
        session,
        name=f"Workflow Test Company {uuid4()}",
        functional_currency="PKR",
    )

    # 2. Create an accounting period for that organization.
    period = create_accounting_period(
        session,
        organization_id=organization.id,
        name="2026 Financial Year",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
    )

    # 3. Retrieve the records from the database.
    retrieved_organization = get_organization(
        session,
        organization_id=organization.id,
    )

    retrieved_period = get_accounting_period(
        session,
        organization_id=organization.id,
        period_id=period.id,
    )

    # 4. Verify that the retrieved records match what we created.
    assert retrieved_organization is not None
    assert retrieved_organization.id == organization.id
    assert retrieved_organization.name == organization.name
    assert retrieved_organization.functional_currency == "PKR"

    assert retrieved_period is not None
    assert retrieved_period.id == period.id
    assert retrieved_period.organization_id == organization.id
    assert retrieved_period.name == "2026 Financial Year"
    assert retrieved_period.start_date == date(2026, 1, 1)
    assert retrieved_period.end_date == date(2026, 12, 31)
    assert retrieved_period.is_closed is False
    
    
def test_reject_duplicate_accounting_period(session):
    organization = create_organization(
        session,
        name=f"Duplicate Test {uuid4()}",
    )

    create_accounting_period(
        session,
        organization_id=organization.id,
        name="FY 2026",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
    )

    with pytest.raises(OrganizationWorkflowError, match="overlaps"):
        create_accounting_period(
            session,
            organization_id=organization.id,
            name="Duplicate FY 2026",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
        )


def test_reject_partially_overlapping_accounting_period(session):
    organization = create_organization(
        session,
        name=f"Overlap Test {uuid4()}",
    )

    create_accounting_period(
        session,
        organization_id=organization.id,
        name="FY 2026",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
    )

    with pytest.raises(OrganizationWorkflowError, match="overlaps"):
        create_accounting_period(
            session,
            organization_id=organization.id,
            name="Overlapping Period",
            start_date=date(2026, 6, 1),
            end_date=date(2027, 5, 31),
        )


def test_allow_consecutive_accounting_periods(session):
    organization = create_organization(
        session,
        name=f"Consecutive Test {uuid4()}",
    )

    first_period = create_accounting_period(
        session,
        organization_id=organization.id,
        name="FY 2026",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
    )

    second_period = create_accounting_period(
        session,
        organization_id=organization.id,
        name="FY 2027",
        start_date=date(2027, 1, 1),
        end_date=date(2027, 12, 31),
    )

    assert first_period.id != second_period.id
    assert second_period.start_date == date(2027, 1, 1)


def test_periods_in_different_organizations_can_overlap(session):
    organization_one = create_organization(
        session,
        name=f"Company One {uuid4()}",
    )

    organization_two = create_organization(
        session,
        name=f"Company Two {uuid4()}",
    )

    period_one = create_accounting_period(
        session,
        organization_id=organization_one.id,
        name="FY 2026",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
    )

    period_two = create_accounting_period(
        session,
        organization_id=organization_two.id,
        name="FY 2026",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
    )

    assert period_one.id != period_two.id