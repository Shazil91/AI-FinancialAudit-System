"""link journal entries to transaction candidates

Revision ID: ff89a088fb54
Revises: e0341182cafd
Create Date: 2026-11-26 17:51:12.328269

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ff89a088fb54'
down_revision: Union[str, Sequence[str], None] = 'e0341182cafd'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade() -> None:
    """Upgrade schema."""

    # First, make the referenced candidate columns unique.
    op.create_unique_constraint(
        'uq_transaction_candidates_organization_id_id',
        'transaction_candidates',
        ['organization_id', 'id'],
    )

    # Add the optional candidate reference to journal entries.
    op.add_column(
        'journal_entries',
        sa.Column(
            'source_transaction_candidate_id',
            sa.UUID(),
            nullable=True,
        ),
    )

    # Ensure one journal entry per transaction candidate.
    op.create_unique_constraint(
        'uq_journal_entry_organization_transaction_candidate',
        'journal_entries',
        ['organization_id', 'source_transaction_candidate_id'],
    )

    # Ensure the candidate belongs to the same organization.
    op.create_foreign_key(
        'fk_journal_entry_transaction_candidate_same_organization',
        'journal_entries',
        'transaction_candidates',
        ['organization_id', 'source_transaction_candidate_id'],
        ['organization_id', 'id'],
        ondelete='RESTRICT',
    )


def downgrade() -> None:
    """Downgrade schema."""

    # Drop the foreign key before dropping its referenced constraint.
    op.drop_constraint(
        'fk_journal_entry_transaction_candidate_same_organization',
        'journal_entries',
        type_='foreignkey',
    )

    op.drop_constraint(
        'uq_journal_entry_organization_transaction_candidate',
        'journal_entries',
        type_='unique',
    )

    op.drop_column(
        'journal_entries',
        'source_transaction_candidate_id',
    )

    op.drop_constraint(
        'uq_transaction_candidates_organization_id_id',
        'transaction_candidates',
        type_='unique',
    )
