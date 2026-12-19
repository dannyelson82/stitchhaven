# StitchHaven progress

Resume here: read `~/stitchhaven-pack/AUTONOMOUS.md`, then this file, then `git status`.

## Current state (2026-12-19, overnight autonomous run)

- **Current phase:** 0.1 (branch `phase-0.1`)
- **Repo:** `/vibe-code/stitchhaven`. Remotes: `upstream` = CrossStitchHelper,
  `origin` = github.com/dannyelson82/stitchhaven (created empty 19 Dec; nothing pushed yet).
- **Push blocker:** the GitHub login on this machine lacks the `workflow` scope, and the
  upstream history contains `.github/workflows/*`, so GitHub refuses the first push.
  Owner fix is OWNER-TODO #1. Until then, all work stays local, in **stacked** branches
  (`phase-0.2` starts from `phase-0.1`, and so on), checked locally with the same commands
  CI runs. Once pushing works: push `main`, then each phase branch, open PRs in order.
- **Test folders:** `/vibe-code/stitchhaven-testcharts/` (outside the repo; empty).

## Phase 0.1 — Fork, foundation and chart storage (branch `phase-0.1`)

Done (commits on `phase-0.1`):
- Pack copied in (server names replaced by generic wording); LOCAL_NOTES.md gitignored.
- GPL-3.0-or-later + NOTICE + MIT notice kept (ADR 0001).
- Image: `/config`, port 7373, `STITCHHAVEN_` settings, UMASK, no uvicorn access log.
- Login (ADR 0002, 0005): setup, sign in/out, sessions, CSRF, throttle, API key,
  security headers, signed-in-only OpenAPI. Audit log (ADR 0003).
- Chart storage (ADR 0004, migration 0007): slots + half direction, blends, catalogue,
  fabric, parking, unpick, event device/source, last stitch, stitch sessions, chart
  sources, designs + versions, stash, symbol memory, user settings. Backups carry them.
- Web: setup/sign-in screens, Account panel, CSRF in `apiFetch`, slots in Dexie cache.
- CI: port 7373, e2e signs in (global setup), `edge.yml`, `privacy.yml`.
- Unraid template, icon (`tools/make_icon.py`).
- Docs: README, CLAUDE.md, ARCHITECTURE.md, SECURITY.md, docs/guide/, upstream-sync.md,
  OWNER-TODO.md, decisions-log.md.

Checks:
- Baseline before changes: 225 backend tests passed.
- New backend tests (auth, migrations up/down, 3/4 + 1/4 slots, backup round trip) pass;
  ruff + mypy clean; frontend typecheck + build pass.
- In progress: full backend suite, local e2e run, local image build (buildx `tower`).

## Next step
- Read results of the full suite / e2e / image build; fix anything; tick the Done-when
  list in this file; then start Phase 0.2 on branch `phase-0.2` (from `phase-0.1`).

## Phase 0.2: suite look (branch `phase-0.2`, unfinished, committed as WIP)
Built:
- gestures (one finger marks, two fingers move), lock, Undo in the header;
- tokens and bundled fonts (`stitchhaven.css`), amber highlight ring, fill look, Settings → Chart;
- four sections, home top with the Continue card, Create/Threads placeholders;
- walkthrough, How it works, (?) help;
- iPhone key strip and five tools; ADR 0006; docs/guide/stitching.md.

Checks:
- Typecheck and build pass.
- The new e2e `sh-phase02-gestures.spec.ts` hasn't been run yet.
- Local e2e can't be trusted: the hand-unpacked Chromium (`~/.local/pwlibs`) crashes on file upload, so 47 of 52 failed for that reason. Use GitHub CI.

Next:
- Update upstream e2e tests for the moved Undo, the phone tools behind More, and Highlight replacing the Colours button.
- Check screen sizes.
- Rerun `pytest tests/test_type_e.py` on a quiet machine (it took 48 s against a 30 s limit while the machine was busy).
- Then phases 0.3+.
