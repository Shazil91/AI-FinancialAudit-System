
"""repair missing source document files table

Revision ID: de91b81a9ca1
Revises: 141206c0f33c
Create Date: 2026-11-08 17:08:46.992961

The source_document_files table is already created by
141206c0f33c. This migration is intentionally a no-op.
"""

from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "de91b81a9ca1"
down_revision: Union[str, Sequence[str], None] = "141206c0f33c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """No operation needed; the previous migration creates the table."""
    pass


def downgrade() -> None:
    """No operation needed."""
    pass
