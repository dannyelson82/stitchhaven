"""StitchHaven (ADR 0036): where the six inherited chart PDFs live.

They are copyrighted (five DMC charts and one LaserArtsDesigns chart), so they're no
longer in the repository. Copies live in the private test folder,
``$STITCHHAVEN_TESTCHARTS/upstream-fixtures/<name>/<file>.pdf`` (path in LOCAL_NOTES.md).
Tests that need them are skipped where the folder isn't there, as in GitHub's checks;
the free charts in ``fixtures/free/`` cover every reader there (``test_free_fixtures``).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("STITCHHAVEN_TESTCHARTS", "/nonexistent")) / "upstream-fixtures"
AVAILABLE = ROOT.is_dir()
REASON = "the inherited chart PDFs are only in the private test folder (STITCHHAVEN_TESTCHARTS)"

needed = pytest.mark.skipif(not AVAILABLE, reason=REASON)
