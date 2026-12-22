"""StitchHaven: migrations run up and down cleanly, empty and with the demo pattern."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

from alembic import command
from app.config import get_settings
from app.db import get_session_factory, reset_engine_cache
from app.migrations import build_alembic_config
from app.seed import DEMO_PATTERN_ID, seed_demo_pattern

NEW_TABLES = {
    "users",
    "auth_sessions",
    "audit_log",
    "thread_catalogue",
    "parking_marks",
    "unpick_flags",
    "stitch_sessions",
    "chart_sources",
    "designs",
    "design_versions",
    "stash",
    "symbol_memory",
    "user_settings",
    "watched_files",
    "api_keys",
}


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setenv("STITCHHAVEN_DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    reset_engine_cache()
    get_settings().ensure_directories()
    yield tmp_path / "data"
    get_settings.cache_clear()
    reset_engine_cache()


def _tables() -> set[str]:
    engine = create_engine(get_settings().database_url)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_up_down_up_on_empty_database(data_dir: Path) -> None:
    config = build_alembic_config()
    command.upgrade(config, "head")
    assert _tables() >= NEW_TABLES
    command.downgrade(config, "0005_progress_extra_layers")
    assert not (NEW_TABLES & _tables())
    command.upgrade(config, "head")
    assert _tables() >= NEW_TABLES


def test_down_and_up_keep_the_demo_pattern(data_dir: Path) -> None:
    config = build_alembic_config()
    command.upgrade(config, "0005_progress_extra_layers")
    # The demo pattern is written with the models of today, so seed at head, step
    # down through our migrations, then back up: data in inherited tables must survive.
    command.upgrade(config, "head")
    with get_session_factory()() as session:
        seed_demo_pattern(session)
    reset_engine_cache()
    command.downgrade(config, "0005_progress_extra_layers")
    engine = create_engine(get_settings().database_url)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM patterns")).scalar() == 1
        cells = conn.execute(
            text("SELECT length(layer_full) FROM grids WHERE pattern_id = :p"),
            {"p": DEMO_PATTERN_ID},
        ).scalar()
        assert cells and cells > 0
    engine.dispose()
    command.upgrade(config, "head")
    engine = create_engine(get_settings().database_url)
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT fabric_over_two FROM patterns WHERE id = :p"), {"p": DEMO_PATTERN_ID}
        ).one()
        assert row[0] in (0, False)
        source = conn.execute(text("SELECT DISTINCT source FROM progress_events")).scalars().all()
        assert set(source) <= {"user"}
    engine.dispose()


def test_the_old_api_key_becomes_the_first_admin_s(data_dir: Path) -> None:
    """StitchHaven (ADR 0034): a key made before personal keys keeps working."""
    from app.auth.tokens import hash_token

    config = build_alembic_config()
    command.upgrade(config, "0009_watch_folder")
    engine = create_engine(get_settings().database_url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (id, username, password_hash, is_admin, created_at) "
                "VALUES ('admin1', 'owner', 'x', 1, '2026-01-01 00:00:00')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO app_meta (key, value, updated_at) VALUES "
                "('api_key_hash', :hash, '2026-01-01'), ('api_key_hint', 'sth_abcd…', '2026-01-01')"
            ),
            {"hash": hash_token("sth_old")},
        )
    command.upgrade(config, "head")
    with engine.connect() as connection:
        rows = connection.execute(text("SELECT user_id, key_hash, hint FROM api_keys")).all()
        left = connection.execute(
            text("SELECT count(*) FROM app_meta WHERE key LIKE 'api_key%'")
        ).scalar()
    engine.dispose()
    assert rows == [("admin1", hash_token("sth_old"), "sth_abcd…")]
    assert left == 0
