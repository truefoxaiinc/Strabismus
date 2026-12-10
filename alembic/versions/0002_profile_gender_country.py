"""Replace phone with gender and country on user profiles.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("users", "phone")
    op.add_column("users", sa.Column("gender", sa.String(50), nullable=True))
    op.add_column("users", sa.Column("country", sa.String(100), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "country")
    op.drop_column("users", "gender")
    op.add_column("users", sa.Column("phone", sa.String(32), nullable=True))
