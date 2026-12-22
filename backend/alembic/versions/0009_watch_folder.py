"""StitchHaven: files seen in the watch folder (ADR 0033)

Revision ID: 0009_watch_folder
Revises: 0008_user_accounts
Create Date: 2026-12-21
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0009_watch_folder"
down_revision: str | None = "0008_user_accounts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "watched_files",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("path", sa.String(1024), nullable=False, unique=True),
        sa.Column("size", sa.Integer, nullable=False),
        sa.Column("mtime", sa.Float, nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("job_id", sa.String(32), nullable=True),
        sa.Column("note", sa.Text, nullable=True),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_watched_files_sha256", "watched_files", ["sha256"])
    op.create_index("ix_watched_files_job_id", "watched_files", ["job_id"])


def downgrade() -> None:
    op.drop_index("ix_watched_files_job_id", "watched_files")
    op.drop_index("ix_watched_files_sha256", "watched_files")
    op.drop_table("watched_files")
