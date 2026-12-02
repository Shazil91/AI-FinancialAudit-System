"""add financial statement document type

Revision ID: cf8b1926edea
Revises: cc1dabaa6e54
"""

from alembic import op


revision = "cf8b1926edea"
down_revision = "cc1dabaa6e54"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Remove the old document type restriction.
    op.drop_constraint(
        "ck_source_documents_valid_type",
        "source_documents",
        type_="check",
    )

    # Add the updated restriction.
    op.create_check_constraint(
        "ck_source_documents_valid_type",
        "source_documents",
        """
        document_type IN (
            'invoice',
            'receipt',
            'bank_statement',
            'general_ledger',
            'trial_balance',
            'financial_statement',
            'contract',
            'other'
        )
        """,
    )


def downgrade() -> None:
    # Restore the original restriction.
    op.drop_constraint(
        "ck_source_documents_valid_type",
        "source_documents",
        type_="check",
    )

    op.create_check_constraint(
        "ck_source_documents_valid_type",
        "source_documents",
        """
        document_type IN (
            'invoice',
            'receipt',
            'bank_statement',
            'general_ledger',
            'trial_balance',
            'contract',
            'other'
        )
        """,
    )