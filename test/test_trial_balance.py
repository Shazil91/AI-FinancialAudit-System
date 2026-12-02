
# test/test_trial_balance.py

from dataclasses import replace
from datetime import date
from app.service.organization import create_accounting_period
import pytest
from uuid import uuid4
from app.service.ledger import (
    create_draft_entry,
    post_entry,
)
from dataclasses import replace

from app.service.trial_balance import (
    TrialBalanceError,
    build_trial_balance,
    verify_trial_balance,
)
from app.service.reversal import reverse_posted_entry


def make_lines(setup, amount="50000"):
    """Create a balanced debit/credit transaction."""
    return [
        {
            "account_id": setup["cash"].id,
            "debit": amount,
            "credit": "0",
        },
        {
            "account_id": setup["revenue"].id,
            "debit": "0",
            "credit": amount,
        },
    ]


def test_trial_balance_after_posted_entry(
    session,
    accounting_setup,
):
    setup = accounting_setup

    entry = create_draft_entry(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
        reference="TB-POSTED-001",
        entry_date=setup["period"].start_date,
        description="Test posted transaction",
        lines=make_lines(setup),
    )

    post_entry(session, entry_id=entry.id)

    trial_balance = build_trial_balance(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
    )

    assert trial_balance.total_debits == trial_balance.total_credits
    assert trial_balance.is_balanced is True

    cash = next(
        row for row in trial_balance.rows
        if row.account_id == setup["cash"].id
    )
    revenue = next(
        row for row in trial_balance.rows
        if row.account_id == setup["revenue"].id
    )

    assert cash.closing_debit == cash.closing_credit + 50000
    assert revenue.closing_credit == revenue.closing_debit + 50000


def test_draft_entry_is_excluded(
    session,
    accounting_setup,
):
    setup = accounting_setup

    create_draft_entry(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
        reference="TB-DRAFT-001",
        entry_date=setup["period"].start_date,
        description="Draft must not affect balances",
        lines=make_lines(setup, "100000"),
    )

    trial_balance = build_trial_balance(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
    )

    assert trial_balance.total_debits == 0
    assert trial_balance.total_credits == 0
    assert trial_balance.is_balanced is True


def test_zero_balance_accounts_are_included(
    session,
    accounting_setup,
):
    setup = accounting_setup

    trial_balance = build_trial_balance(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
    )

    account_ids = {
        row.account_id for row in trial_balance.rows
    }

    assert setup["cash"].id in account_ids
    assert setup["revenue"].id in account_ids
    assert setup["expense"].id in account_ids


def test_verify_balanced_trial_balance(
    session,
    accounting_setup,
):
    setup = accounting_setup

    trial_balance = build_trial_balance(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
    )

    # No exception means verification succeeded.
    verify_trial_balance(trial_balance)


def test_verify_unbalanced_trial_balance(
    session,
    accounting_setup,
):
    setup = accounting_setup

    trial_balance = build_trial_balance(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
    )

    # Create an actual difference between debit and credit totals.
    unbalanced = replace(
        trial_balance,
        total_debits=trial_balance.total_debits + 100,
        is_balanced=False,
    )

    with pytest.raises(
        TrialBalanceError,
        match="Trial Balance is not balanced",
    ):
        verify_trial_balance(unbalanced)


def test_wrong_organization_is_rejected(
    session,
    accounting_setup,
):
    setup = accounting_setup

    # Generate a different organization ID.
    wrong_organization_id = uuid4()

    with pytest.raises(
        TrialBalanceError,
        match="does not exist",
    ):
        build_trial_balance(
            session,
            organization_id=wrong_organization_id,
            period_id=setup["period"].id,
        )



def test_opening_balances_include_previous_transactions(
    session,
    accounting_setup,
):
    setup = accounting_setup
    organization_id = setup["organization"].id

    # 1. Create the previous accounting period (2025).
    previous_period = create_accounting_period(
        session,
        organization_id=organization_id,
        name="Previous Financial Year",
        start_date=date(2025, 1, 1),
        end_date=date(2025, 12, 31),
    )

    # 2. Record a transaction in the previous period.
    previous_entry = create_draft_entry(
        session,
        organization_id=organization_id,
        period_id=previous_period.id,
        reference="TB-OPENING-001",
        entry_date=date(2025, 12, 31),
        description="Previous period transaction",
        lines=make_lines(setup, "30000"),
    )

    post_entry(session, entry_id=previous_entry.id)

    # 3. Record a transaction in the current period (2026).
    current_entry = create_draft_entry(
        session,
        organization_id=organization_id,
        period_id=setup["period"].id,
        reference="TB-CURRENT-001",
        entry_date=date(2026, 1, 1),
        description="Current period transaction",
        lines=make_lines(setup, "20000"),
    )

    post_entry(session, entry_id=current_entry.id)

    # 4. Build the current period's Trial Balance.
    trial_balance = build_trial_balance(
        session,
        organization_id=organization_id,
        period_id=setup["period"].id,
    )

    cash = next(
        row for row in trial_balance.rows
        if row.account_id == setup["cash"].id
    )

    revenue = next(
        row for row in trial_balance.rows
        if row.account_id == setup["revenue"].id
    )

    # 5. Verify Cash balances.
    assert cash.opening_debit == 30000
    assert cash.period_debit == 20000
    assert cash.closing_debit == 50000

    # 6. Verify Revenue balances.
    assert revenue.opening_credit == 30000
    assert revenue.period_credit == 20000
    assert revenue.closing_credit == 50000

    # 7. Verify the Trial Balance.
    assert trial_balance.is_balanced is True
    verify_trial_balance(trial_balance)




def test_period_start_and_end_transactions_are_included(
    session,
    accounting_setup,
):
    setup = accounting_setup

    # Transaction on the first day of the period.
    first_entry = create_draft_entry(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
        reference="TB-FIRST-DAY",
        entry_date=date(2026, 1, 1),
        description="First day transaction",
        lines=make_lines(setup, "10000"),
    )

    post_entry(session, entry_id=first_entry.id)

    # Transaction on the last day of the period.
    last_entry = create_draft_entry(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
        reference="TB-LAST-DAY",
        entry_date=date(2026, 12, 31),
        description="Last day transaction",
        lines=make_lines(setup, "20000"),
    )

    post_entry(session, entry_id=last_entry.id)

    trial_balance = build_trial_balance(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
    )

    cash = next(
        row for row in trial_balance.rows
        if row.account_id == setup["cash"].id
    )

    assert cash.period_debit == 30000
    assert cash.closing_debit == 30000

    assert trial_balance.is_balanced is True




def test_future_transactions_are_excluded(
    session,
    accounting_setup,
):
    setup = accounting_setup

    # Create a transaction on January 1, 2027.
    future_period = create_accounting_period(
        session,
        organization_id=setup["organization"].id,
        name="Future Financial Year",
        start_date=date(2027, 1, 1),
        end_date=date(2027, 12, 31),
    )

    future_entry = create_draft_entry(
        session,
        organization_id=setup["organization"].id,
        period_id=future_period.id,
        reference="TB-FUTURE-001",
        entry_date=date(2027, 1, 1),
        description="Future period transaction",
        lines=make_lines(setup, "50000"),
    )

    post_entry(session, entry_id=future_entry.id)

    # Build the 2026 Trial Balance.
    trial_balance = build_trial_balance(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
    )

    cash = next(
        row for row in trial_balance.rows
        if row.account_id == setup["cash"].id
    )

    # Future transaction must not affect 2026.
    assert cash.opening_debit == 0
    assert cash.period_debit == 0
    assert cash.closing_debit == 0

    assert trial_balance.total_debits == 0
    assert trial_balance.total_credits == 0
    assert trial_balance.is_balanced is True



def test_reversed_entry_cancels_out_in_trial_balance(
    session,
    accounting_setup,
):
    setup = accounting_setup

    # 1. Create and post the original transaction.
    original = create_draft_entry(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
        reference="TB-REV-ORIGINAL",
        entry_date=date(2026, 1, 10),
        description="Original cash sale",
        lines=make_lines(setup, "50000"),
    )

    post_entry(session, entry_id=original.id)

    # 2. Reverse the original transaction.
    reversal = reverse_posted_entry(
        session,
        organization_id=setup["organization"].id,
        original_entry_id=original.id,
        reversal_period_id=setup["period"].id,
        reversal_date=date(2026, 1, 15),
        reversal_reference="TB-REV-001",
    )

    # 3. Build the Trial Balance.
    trial_balance = build_trial_balance(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
    )

    cash = next(
        row for row in trial_balance.rows
        if row.account_id == setup["cash"].id
    )

    revenue = next(
        row for row in trial_balance.rows
        if row.account_id == setup["revenue"].id
    )

    # 4. Original and reversal should cancel each other.
    assert cash.period_debit == 50000
    assert cash.period_credit == 50000

    assert revenue.period_debit == 50000
    assert revenue.period_credit == 50000

    assert cash.closing_debit == 0
    assert cash.closing_credit == 0

    assert revenue.closing_debit == 0
    assert revenue.closing_credit == 0

    # 5. Both entries should remain posted.
    assert original.status == "posted"
    assert reversal.status == "posted"

    assert reversal.reversal_of_entry_id == original.id

    # 6. Trial Balance must remain balanced.
    assert trial_balance.total_debits == 0
    assert trial_balance.total_credits == 0
    assert trial_balance.is_balanced is True

    verify_trial_balance(trial_balance)




def test_reversal_in_different_accounting_period(
    session,
    accounting_setup,
):
    setup = accounting_setup
    organization_id = setup["organization"].id

    # 1. Create the previous accounting period (2025).
    previous_period = create_accounting_period(
        session,
        organization_id=organization_id,
        name="Previous Financial Year",
        start_date=date(2025, 1, 1),
        end_date=date(2025, 12, 31),
    )

    # 2. Create and post the original transaction in 2025.
    original = create_draft_entry(
        session,
        organization_id=organization_id,
        period_id=previous_period.id,
        reference="TB-CROSS-REV-ORIGINAL",
        entry_date=date(2025, 12, 15),
        description="Original cash sale",
        lines=make_lines(setup, "50000"),
    )

    post_entry(session, entry_id=original.id)

    # 3. Reverse the original transaction in 2026.
    reversal = reverse_posted_entry(
        session,
        organization_id=organization_id,
        original_entry_id=original.id,
        reversal_period_id=setup["period"].id,
        reversal_date=date(2026, 1, 10),
        reversal_reference="TB-CROSS-REV-001",
    )

    # 4. Build the 2026 Trial Balance.
    trial_balance = build_trial_balance(
        session,
        organization_id=organization_id,
        period_id=setup["period"].id,
    )

    cash = next(
        row for row in trial_balance.rows
        if row.account_id == setup["cash"].id
    )

    revenue = next(
        row for row in trial_balance.rows
        if row.account_id == setup["revenue"].id
    )

    # 5. Verify Cash balances.
    assert cash.opening_debit == 50000
    assert cash.period_credit == 50000
    assert cash.closing_debit == 0
    assert cash.closing_credit == 0

    # 6. Verify Revenue balances.
    assert revenue.opening_credit == 50000
    assert revenue.period_debit == 50000
    assert revenue.closing_debit == 0
    assert revenue.closing_credit == 0

    # 7. Verify the reversal and original entries.
    assert original.status == "posted"
    assert reversal.status == "posted"
    assert reversal.reversal_of_entry_id == original.id

    # 8. Verify the complete Trial Balance.
    assert trial_balance.total_debits == 0
    assert trial_balance.total_credits == 0
    assert trial_balance.is_balanced is True

    verify_trial_balance(trial_balance)
    
    
def test_verify_rejects_incorrect_summary_totals(
    session,
    accounting_setup,
):
    setup = accounting_setup

    trial_balance = build_trial_balance(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
    )

    incorrect_summary = replace(
        trial_balance,
        total_debits=trial_balance.total_debits + 100,
        total_credits=trial_balance.total_credits + 100,
    )

    with pytest.raises(
        TrialBalanceError,
        match="does not match the sum of account rows",
    ):
        verify_trial_balance(incorrect_summary)


def test_verify_rejects_incorrect_balanced_flag(
    session,
    accounting_setup,
):
    setup = accounting_setup

    trial_balance = build_trial_balance(
        session,
        organization_id=setup["organization"].id,
        period_id=setup["period"].id,
    )

    incorrect_flag = replace(
        trial_balance,
        is_balanced=False,
    )

    with pytest.raises(
        TrialBalanceError,
        match="is_balanced flag",
    ):
        verify_trial_balance(incorrect_flag)