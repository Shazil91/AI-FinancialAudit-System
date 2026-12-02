"""add cash flow category to accounts

Revision ID: 833a66e03e69
Revises: 510913f8070e
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "833a66e03e69"
down_revision: Union[str, Sequence[str], None] = "510913f8070e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column(
            "cash_flow_category",
            sa.String(length=20),
            nullable=True,
        ),
    )

    op.create_check_constraint(
        "ck_account_cash_flow_category",
        "accounts",
        """
        cash_flow_category IS NULL OR
        cash_flow_category IN ('operating', 'investing', 'financing')
        """,
    )

    op.create_check_constraint(
        "ck_cash_equivalent_no_cash_flow_category",
        "accounts",
        "is_cash_equivalent = false OR cash_flow_category IS NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_cash_equivalent_no_cash_flow_category",
        "accounts",
        type_="check",
    )

    op.drop_constraint(
        "ck_account_cash_flow_category",
        "accounts",
        type_="check",
    )

    op.drop_column("accounts", "cash_flow_category")