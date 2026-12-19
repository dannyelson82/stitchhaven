"""StitchHaven: chart storage additions (SPEC-ADDENDUM-2026-12 §2, ADR 0004)

Fractional slots with direction, blends, thread catalogue, fabric per chart, parking
marks, unpick flags, event source/device, last-stitch marker, stitching sessions,
chart sources, designs and design versions, stash, symbol memory, user settings.

Revision ID: 0007_chart_storage
Revises: 0006_auth
Create Date: 2026-12-19
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0007_chart_storage"
down_revision: str | None = "0006_auth"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ts(name: str, nullable: bool = False) -> sa.Column[sa.DateTime]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _pattern_fk(index: bool = True) -> sa.Column[sa.String]:
    return sa.Column(
        "pattern_id",
        sa.String(32),
        sa.ForeignKey("patterns.id", ondelete="CASCADE"),
        nullable=False,
        index=index,
    )


def upgrade() -> None:
    op.create_table(
        "thread_catalogue",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("brand", sa.String(32), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("lab_l", sa.Float(), nullable=False),
        sa.Column("lab_a", sa.Float(), nullable=False),
        sa.Column("lab_b", sa.Float(), nullable=False),
        sa.Column("srgb_hex", sa.String(7), nullable=False),
        sa.Column("p3", sa.String(64), nullable=True),
        sa.Column("cal_l", sa.Float(), nullable=True),
        sa.Column("cal_a", sa.Float(), nullable=True),
        sa.Column("cal_b", sa.Float(), nullable=True),
        _ts("checked_at", nullable=True),
        sa.Column("checked_by", sa.String(64), nullable=True),
        sa.Column("source", sa.String(200), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.UniqueConstraint("brand", "code"),
    )

    with op.batch_alter_table("patterns") as batch:
        batch.add_column(sa.Column("fabric_type", sa.String(32), nullable=True))
        batch.add_column(
            sa.Column("fabric_over_two", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch.add_column(sa.Column("fabric_name", sa.String(100), nullable=True))
        batch.add_column(sa.Column("fabric_lab_l", sa.Float(), nullable=True))
        batch.add_column(sa.Column("fabric_lab_a", sa.Float(), nullable=True))
        batch.add_column(sa.Column("fabric_lab_b", sa.Float(), nullable=True))

    with op.batch_alter_table("palette_entries") as batch:
        batch.add_column(sa.Column("catalogue_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("blend_brand", sa.String(32), nullable=True))
        batch.add_column(sa.Column("blend_code", sa.String(32), nullable=True))
        batch.add_column(sa.Column("blend_strands", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_palette_entries_catalogue",
            "thread_catalogue",
            ["catalogue_id"],
            ["id"],
            ondelete="SET NULL",
        )

    with op.batch_alter_table("grids") as batch:
        batch.add_column(sa.Column("layer_half_dir", sa.LargeBinary(), nullable=True))
        batch.add_column(sa.Column("layer_slots", sa.LargeBinary(), nullable=True))

    with op.batch_alter_table("progress") as batch:
        batch.add_column(sa.Column("bitmap_slots", sa.LargeBinary(), nullable=True))
        batch.add_column(sa.Column("last_row", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("last_col", sa.Integer(), nullable=True))
        batch.add_column(_ts("last_at", nullable=True))

    with op.batch_alter_table("progress_events") as batch:
        batch.add_column(sa.Column("device", sa.String(64), nullable=True))
        batch.add_column(sa.Column("source", sa.String(64), nullable=False, server_default="user"))
        batch.add_column(
            sa.Column("counts_for_today", sa.Boolean(), nullable=False, server_default=sa.true())
        )

    op.create_table(
        "parking_marks",
        sa.Column("id", sa.String(32), primary_key=True),
        _pattern_fk(),
        sa.Column("palette_index", sa.Integer(), nullable=False),
        sa.Column("row", sa.Integer(), nullable=False),
        sa.Column("col", sa.Integer(), nullable=False),
        sa.Column("corner", sa.String(2), nullable=False, server_default="tl"),
        _ts("created_at"),
    )
    op.create_table(
        "unpick_flags",
        sa.Column("id", sa.String(32), primary_key=True),
        _pattern_fk(),
        sa.Column("layer", sa.String(16), nullable=False, server_default="full"),
        sa.Column("index", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        _ts("created_at"),
    )
    op.create_table(
        "stitch_sessions",
        sa.Column("id", sa.String(32), primary_key=True),
        _pattern_fk(),
        _ts("started_at"),
        _ts("ended_at", nullable=True),
        sa.Column("stitch_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("device", sa.String(64), nullable=True),
    )
    op.create_table(
        "chart_sources",
        sa.Column("id", sa.String(32), primary_key=True),
        _pattern_fk(),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("part_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("area_x", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("area_y", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("area_width", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("area_height", sa.Integer(), nullable=False, server_default="0"),
        _ts("added_at"),
    )
    op.create_table(
        "designs",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("owner_id", sa.String(64), nullable=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("image_path", sa.String(255), nullable=True),
        sa.Column("crop_json", sa.Text(), nullable=True),
        sa.Column("background_mask", sa.LargeBinary(), nullable=True),
        sa.Column("protect_mask", sa.LargeBinary(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("fabric_json", sa.Text(), nullable=True),
        sa.Column("preset", sa.String(32), nullable=False, server_default="classic"),
        sa.Column("settings_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("quality_json", sa.Text(), nullable=True),
        sa.Column(
            "pattern_id",
            sa.String(32),
            sa.ForeignKey("patterns.id", ondelete="SET NULL"),
            nullable=True,
        ),
        _ts("created_at"),
        _ts("updated_at"),
    )
    op.create_table(
        "design_versions",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "design_id",
            sa.String(32),
            sa.ForeignKey("designs.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("layer_full", sa.LargeBinary(), nullable=False),
        sa.Column("layers_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("palette_json", sa.Text(), nullable=False),
        sa.Column("note", sa.String(200), nullable=True),
        _ts("created_at"),
        sa.UniqueConstraint("design_id", "version"),
    )
    for table, extra in (
        ("stash", sa.Column("skeins", sa.Float(), nullable=False, server_default="0")),
        ("symbol_memory", sa.Column("symbol", sa.String(8), nullable=False)),
    ):
        op.create_table(
            table,
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("owner_id", sa.String(64), nullable=True),
            sa.Column("brand", sa.String(32), nullable=False),
            sa.Column("code", sa.String(32), nullable=False),
            extra,
            sa.UniqueConstraint("owner_id", "brand", "code"),
        )
    op.create_table(
        "user_settings",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("owner_id", sa.String(64), nullable=True),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
        _ts("updated_at"),
        sa.UniqueConstraint("owner_id", "key"),
    )


def downgrade() -> None:
    for table in (
        "user_settings",
        "symbol_memory",
        "stash",
        "design_versions",
        "designs",
        "chart_sources",
        "stitch_sessions",
        "unpick_flags",
        "parking_marks",
    ):
        op.drop_table(table)
    with op.batch_alter_table("progress_events") as batch:
        batch.drop_column("counts_for_today")
        batch.drop_column("source")
        batch.drop_column("device")
    with op.batch_alter_table("progress") as batch:
        batch.drop_column("last_at")
        batch.drop_column("last_col")
        batch.drop_column("last_row")
        batch.drop_column("bitmap_slots")
    with op.batch_alter_table("grids") as batch:
        batch.drop_column("layer_slots")
        batch.drop_column("layer_half_dir")
    with op.batch_alter_table("palette_entries") as batch:
        batch.drop_constraint("fk_palette_entries_catalogue", type_="foreignkey")
        batch.drop_column("blend_strands")
        batch.drop_column("blend_code")
        batch.drop_column("blend_brand")
        batch.drop_column("catalogue_id")
    with op.batch_alter_table("patterns") as batch:
        for column in (
            "fabric_lab_b",
            "fabric_lab_a",
            "fabric_lab_l",
            "fabric_name",
            "fabric_over_two",
            "fabric_type",
        ):
            batch.drop_column(column)
    op.drop_table("thread_catalogue")
