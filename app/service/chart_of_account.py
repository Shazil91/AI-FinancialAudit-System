
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.accounting import Account, Organization


class ChartOfAccountsError(ValueError):
    """Raised when a chart-of-accounts rule is violated."""


VALID_ACCOUNT_TYPES = {
    "asset",
    "liability",
    "equity",
    "revenue",
    "expense",
}

VALID_CASH_FLOW_CATEGORIES = {
    "operating",
    "investing",
    "financing",
}


def create_account(
    session: Session,
    *,
    organization_id: UUID,
    code: str,
    name: str,
    account_type: str,
    is_cash_equivalent: bool = False,
    cash_flow_category: str | None = None,
    description: str | None = None,
) -> Account:
    """Create an account. Flushes but does not commit."""

    cleaned_code = code.strip()
    cleaned_name = name.strip()
    cleaned_type = account_type.strip().lower()
    cleaned_cash_flow_category = (
        cash_flow_category.strip().lower()
        if cash_flow_category
        else None
    )

    if not cleaned_code:
        raise ChartOfAccountsError("Account code cannot be empty.")

    if len(cleaned_code) > 30:
        raise ChartOfAccountsError(
            "Account code cannot exceed 30 characters."
        )

    if not cleaned_name:
        raise ChartOfAccountsError("Account name cannot be empty.")

    if len(cleaned_name) > 200:
        raise ChartOfAccountsError(
            "Account name cannot exceed 200 characters."
        )

    if cleaned_type not in VALID_ACCOUNT_TYPES:
        raise ChartOfAccountsError(
            "Invalid account type. Use asset, liability, equity, "
            "revenue, or expense."
        )

    if cleaned_cash_flow_category not in (
        VALID_CASH_FLOW_CATEGORIES | {None}
    ):
        raise ChartOfAccountsError(
            "Cash flow category must be operating, investing, "
            "financing, or null."
        )

    if is_cash_equivalent and cleaned_cash_flow_category is not None:
        raise ChartOfAccountsError(
            "Cash-equivalent accounts cannot have a cash-flow category."
        )

    organization = session.get(Organization, organization_id)

    if organization is None:
        raise ChartOfAccountsError("Organization not found.")

    existing_account = session.scalar(
        select(Account).where(
            Account.organization_id == organization_id,
            Account.code == cleaned_code,
        )
    )

    if existing_account is not None:
        raise ChartOfAccountsError(
            f"Account code '{cleaned_code}' already exists "
            "in this organization."
        )

    account = Account(
        organization_id=organization_id,
        code=cleaned_code,
        name=cleaned_name,
        account_type=cleaned_type,
        is_active=True,
        is_cash_equivalent=is_cash_equivalent,
        cash_flow_category=cleaned_cash_flow_category,
        description=description.strip() if description else None,
    )

    session.add(account)

    try:
        session.flush()
    except IntegrityError as exc:
        raise ChartOfAccountsError(
            f"Account code '{cleaned_code}' already exists "
            "in this organization, or violates an account constraint."
        ) from exc

    return account


def get_account(
    session: Session,
    *,
    organization_id: UUID,
    account_id: UUID,
) -> Account | None:
    """Retrieve an account only if it belongs to this organization."""

    return session.scalar(
        select(Account).where(
            Account.id == account_id,
            Account.organization_id == organization_id,
        )
    )


def list_accounts(
    session: Session,
    *,
    organization_id: UUID,
    include_inactive: bool = True,
) -> list[Account]:
    """List an organization's accounts in account-code order."""

    statement = select(Account).where(
        Account.organization_id == organization_id
    )

    if not include_inactive:
        statement = statement.where(Account.is_active.is_(True))

    return session.scalars(
        statement.order_by(Account.code)
    ).all()
