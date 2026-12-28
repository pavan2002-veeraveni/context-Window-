"""Add users table and created_by audit columns for RBAC."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_add_users_and_rbac"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("username", sa.String(64), nullable=False, unique=True),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("role", sa.String(32), nullable=False, server_default="viewer"),
        sa.Column("password_hash", sa.String(256), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_username", "users", ["username"], unique=True)
    op.create_index("ix_users_role", "users", ["role"])

    op.add_column("conversations", sa.Column("created_by", sa.String(36), nullable=True))
    op.create_foreign_key(
        "fk_conversations_created_by_users",
        "conversations",
        "users",
        ["created_by"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_conversations_created_by", "conversations", ["created_by"])

    op.add_column("assessment_runs", sa.Column("created_by", sa.String(36), nullable=True))
    op.create_foreign_key(
        "fk_assessment_runs_created_by_users",
        "assessment_runs",
        "users",
        ["created_by"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_assessment_runs_created_by", "assessment_runs", ["created_by"])


def downgrade() -> None:
    op.drop_index("ix_assessment_runs_created_by", table_name="assessment_runs")
    op.drop_constraint("fk_assessment_runs_created_by_users", "assessment_runs", type_="foreignkey")
    op.drop_column("assessment_runs", "created_by")

    op.drop_index("ix_conversations_created_by", table_name="conversations")
    op.drop_constraint("fk_conversations_created_by_users", "conversations", type_="foreignkey")
    op.drop_column("conversations", "created_by")

    op.drop_index("ix_users_role", table_name="users")
    op.drop_index("ix_users_username", table_name="users")
    op.drop_table("users")
