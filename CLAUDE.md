# Instructions for Claude Code

StitchHaven is a self-hosted cross-stitch chart tracker and pattern maker for Unraid,
part of the Haven suite. It is a fork of CrossStitchHelper (MIT); StitchHaven is
GPL-3.0-or-later. Before any work, read ARCHITECTURE.md and SECURITY.md; decisions are
in docs/adr/; the plan is docs/plans/ROADMAP.md (phases with "Done when" checks), with
SPEC.md and docs/plans/SPEC-ADDENDUM-2026-12.md (the addendum wins where they
disagree). Progress: docs/plans/progress.md. Things waiting on the owner:
docs/plans/OWNER-TODO.md.

## Rules
- Work in roadmap phase order. A change to a decision needs a new ADR in docs/adr/ and a
  line in docs/plans/decisions-log.md.
- One branch and PR per phase or chunk; CI must pass; squash merge. Conventional,
  signed commits (`feat:`, `fix:`, `docs:`, `test:`, `chore:`). Never push to main.
- Keep changes to inherited CrossStitchHelper code small and marked `StitchHaven:` so
  upstream fixes still merge. New features go in their own modules (`app/models_*.py`,
  `app/auth/`, ...). Record upstream merges in docs/upstream-sync.md.
- Document user-facing changes in docs/guide/ in the same PR (plain words, numbered
  steps, button names exactly as on screen).
- Never commit secrets, real chart files or photos, or personal infrastructure details
  (IPs, hostnames, container names, GPU model). Those go in the gitignored
  LOCAL_NOTES.md. CI's Privacy check (`.github/scripts/privacy-check.py`) enforces part
  of this.
- Test charts and photos live outside the repo (path in LOCAL_NOTES.md). Commit only
  derived expectations and synthetic or generated fixtures. The six inherited
  (copyrighted) upstream PDFs are no longer in the repo: copies are in the test folder
  under `upstream-fixtures/`; CI uses the free charts in `fixtures/free/` (ADR 0036).
- No sudo, no Docker socket. Images are built by GitHub Actions only.
- Every API router except health and auth is protected by `require_user`
  (`app/main.py`). New destructive actions call `audit.record`.
- Parser, clustering and colour logic stay pure functions with thorough tests.
- AI output is never written as fact: it's tagged `ai:<model>` and shown in review.
- Everything works without AI and without any network call to a third party.
- The owner has very little coding experience: explain in plain words and give exact
  numbered steps for anything they must do.

## Inherited rules that still hold (from CrossStitchHelper's CLAUDE.md)
- Progress is stored separately from the grid; a re-import never overwrites progress.
- Grid rendering is `<canvas>`, never one DOM element per cell; test with the 45,900-cell
  demo pattern.
- Extraction heuristics are measured on the file at hand, never assumed; run the
  `verify-extraction-fixtures` skill before calling an engine change done.
- User-facing strings go through i18n (`frontend/src/i18n/en.ts` and `fr.ts`; a missing
  key breaks the build). Code, comments and docs are in English.
- Full upstream guide: docs/upstream/CrossStitchHelper-CLAUDE.md.

## Commands
Backend (in `backend/`):
- Set up: `uv venv -p 3.12 .venv && uv pip install --python .venv/bin/python -e ".[dev]"`
- Tests: `.venv/bin/pytest -q` (about 10 minutes: the fixture PDFs are slow)
- Lint and types: `.venv/bin/ruff check . && .venv/bin/mypy`
- Format new files only: `.venv/bin/ruff format <files>` (upstream files aren't
  ruff-formatted; leave them so merges stay clean)
- Run: `STITCHHAVEN_DATA_DIR=./dev-data .venv/bin/uvicorn app.main:app --port 8000`
  (add `STITCHHAVEN_FRONTEND_DIST=../frontend/dist` to serve a built UI)

Frontend (in `frontend/`):
- `npm ci`, `npm run typecheck`, `npm run build`
- Dev server: `npm run dev` (port 5173, proxies `/api` to 8000)
- e2e: `PLAYWRIGHT_BASE_URL=http://127.0.0.1:8000 npm run test:e2e` against a running
  backend with the demo pattern seeded (`backend/scripts/seed_demo_pattern.py`); the
  global setup creates or signs in the `e2e-admin` account.
