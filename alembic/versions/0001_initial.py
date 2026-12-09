"""Initial schema.

Revision ID: 0001
Revises: None
"""

import sqlalchemy as sa

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

image_purpose = sa.Enum("PROFILE", "SCREENING", name="imagepurpose")
alignment_status = sa.Enum("ORTHOTROPIC", "POSSIBLE_MISALIGNMENT", "UNABLE_TO_ASSESS", name="alignmentstatus")
deviation_type = sa.Enum("HORIZONTAL", "VERTICAL", "UNDETERMINED", "NONE", name="deviationtype")


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("full_name", sa.String(150), nullable=False),
        sa.Column("phone", sa.String(32)),
        sa.Column("date_of_birth", sa.Date()),
        sa.Column("profile_picture_key", sa.String(500)),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "image_assets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("purpose", image_purpose, nullable=False),
        sa.Column("storage_key", sa.String(500), nullable=False, unique=True),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_image_assets_user_id", "image_assets", ["user_id"])

    op.create_table(
        "screening_results",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("image_id", sa.Uuid(), sa.ForeignKey("image_assets.id", ondelete="SET NULL")),
        sa.Column("status", alignment_status, nullable=False),
        sa.Column("deviation_type", deviation_type, nullable=False),
        sa.Column("subtype", sa.String(50)),
        sa.Column("affected_eye", sa.String(30)),
        sa.Column("dx", sa.Float()),
        sa.Column("dy", sa.Float()),
        sa.Column("confidence", sa.Float()),
        sa.Column("image_quality", sa.String(30), nullable=False),
        sa.Column("requires_professional_review", sa.Boolean(), nullable=False),
        sa.Column("algorithm_version", sa.String(50), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_screening_results_user_id", "screening_results", ["user_id"])
    op.create_index("ix_screening_results_status", "screening_results", ["status"])
    op.create_index("ix_screening_results_created_at", "screening_results", ["created_at"])

    op.create_table(
        "password_resets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_password_resets_user_id", "password_resets", ["user_id"])
    op.create_index("ix_password_resets_token_hash", "password_resets", ["token_hash"], unique=True)


def downgrade() -> None:
    op.drop_table("password_resets")
    op.drop_table("screening_results")
    op.drop_table("image_assets")
    op.drop_table("users")
    deviation_type.drop(op.get_bind(), checkfirst=True)
    alignment_status.drop(op.get_bind(), checkfirst=True)
    image_purpose.drop(op.get_bind(), checkfirst=True)
