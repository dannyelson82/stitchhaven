"""StitchHaven: user accounts (ADR 0011)

Disabled accounts, one-time invite links, the owner of import jobs, and where a
shared chart came from.

Revision ID: 0008_user_accounts
Revises: 0007_chart_storage
Create Date: 2026-12-19
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0008_user_accounts"
down_revision: str | None = "0007_chart_storage"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("import_jobs") as batch:
        batch.add_column(sa.Column("owner_id", sa.String(64), nullable=True))
        batch.create_index("ix_import_jobs_owner_id", ["owner_id"])
    with op.batch_alter_table("patterns") as batch:
        batch.add_column(sa.Column("shared_by", sa.String(64), nullable=True))
        batch.add_column(sa.Column("shared_from", sa.String(32), nullable=True))
        batch.create_index("ix_patterns_owner_id", ["owner_id"])
    op.create_table(
        "invites",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("note", sa.String(100), nullable=True),
        sa.Column("created_by", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("used_by", sa.String(32), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("invites")
    with op.batch_alter_table("patterns") as batch:
        batch.drop_index("ix_patterns_owner_id")
        batch.drop_column("shared_from")
        batch.drop_column("shared_by")
    with op.batch_alter_table("import_jobs") as batch:
        batch.drop_index("ix_import_jobs_owner_id")
        batch.drop_column("owner_id")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("disabled_at")
