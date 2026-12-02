# test/test_chart_of_account.py

import pytest

from app.service.chart_of_account import (
    ChartOfAccountsError,
    create_account,
    get_account,
    list_accounts,
)


def test_create_retrieve_and_list_account(session, accounting_setup):
    organization = accounting_setup["organization"]

    # Create an account.
    account = create_account(
        session,
        organization_id=organization.id,
        code="1200",
        name="Accounts Receivable",
        account_type="asset",
        description="Amounts owed by customers.",
    )

    # Retrieve the account.
    retrieved_account = get_account(
        session,
        organization_id=organization.id,
        account_id=account.id,
    )

    assert retrieved_account is not None
    assert retrieved_account.id == account.id
    assert retrieved_account.code == "1200"
    assert retrieved_account.name == "Accounts Receivable"
    assert retrieved_account.account_type == "asset"

    # List accounts belonging to this organization.
    accounts = list_accounts(
        session,
        organization_id=organization.id,
    )

    account_ids = {item.id for item in accounts}

    assert account.id in account_ids
    assert len(accounts) == 4  # 3 fixture accounts + the new account


def test_duplicate_account_code_is_rejected(session, accounting_setup):
    organization = accounting_setup["organization"]

    # The fixture already created account code "1000" for Cash.
    with pytest.raises(
        ChartOfAccountsError,
        match="already exists",
    ):
        create_account(
            session,
            organization_id=organization.id,
            code="1000",
            name="Another Cash Account",
            account_type="asset",
        )