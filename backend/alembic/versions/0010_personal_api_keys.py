"""StitchHaven: one API key per person (ADR 0034)

The old single key (``app_meta`` api_key_hash / api_key_hint) acted as the first
admin; it is kept, as that admin's own key.

Revision ID: 0010_personal_api_keys
Revises: 0009_watch_folder
Create Date: 2026-12-22
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import op

revision: str = "0010_personal_api_keys"
down_revision: str | None = "0009_watch_folder"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "api_keys",
        sa.Column(
            "user_id",
            sa.String(32),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("hint", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
    )
    bind = op.get_bind()
    meta = dict(
        bind.execute(
            sa.text("SELECT key, value FROM app_meta WHERE key IN ('api_key_hash', 'api_key_hint')")
        ).all()
    )
    admin = bind.execute(
        sa.text("SELECT id FROM users WHERE is_admin = 1 ORDER BY created_at LIMIT 1")
    ).scalar()
    if "api_key_hash" in meta and admin is not None:
        bind.execute(
            sa.text(
                "INSERT INTO api_keys (user_id, key_hash, hint, created_at) "
                "VALUES (:user, :hash, :hint, :now)"
            ),
            {
                "user": admin,
                "hash": meta["api_key_hash"],
                "hint": meta.get("api_key_hint") or "sth_…",
                "now": datetime.now(UTC),
            },
        )
    bind.execute(sa.text("DELETE FROM app_meta WHERE key IN ('api_key_hash', 'api_key_hint')"))


def downgrade() -> None:
    op.drop_table("api_keys")
