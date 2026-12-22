# StitchHaven architecture

How StitchHaven is built today. The plan and its reasons are in `SPEC.md` (November
2026), `docs/plans/SPEC-ADDENDUM-2026-12.md` (newer decisions, wins on conflict) and
`docs/plans/ROADMAP.md`. Decisions are recorded in `docs/adr/`. The inherited
CrossStitchHelper specification is `docs/specification.md` (engines, data model, sync).

## 1. Shape

One container, one port (7373), one data folder (`/config`).

```
iPhone / iPad / computer (Safari, home-screen PWA)
  React + TypeScript + Vite, <canvas> tracker, IndexedDB cache + pending-marks queue
        │ HTTPS (Tailscale Serve or a reverse proxy) or plain HTTP (online only)
        ▼
StitchHaven container
  FastAPI (uvicorn) ── /api/* REST + the built web app
  ├─ auth (sessions, CSRF, API key, audit log)            app/auth/, app/audit.py
  ├─ patterns, progress sync, activity, export            app/api/patterns.py
  ├─ import wizard + engines A, B/C, E (vector PDFs)      app/api/imports.py, app/type_*.py
  ├─ recipes (file fingerprints)                          app/fingerprint.py
  ├─ backup/restore + daily auto-backup                   app/backup.py, app/auto_backup.py
  └─ SQLite /config/stitchhaven.db (Alembic migrations at start)
```

## 2. Code layout

| Path | What |
|---|---|
| `backend/app/models.py` | Inherited tables (patterns, palette, grids, progress, events, recipes, import jobs) with marked StitchHaven columns |
| `backend/app/models_auth.py` | users, auth_sessions, audit_log |
| `backend/app/models_stitch.py` | Chart storage additions (ADR 0004) |
| `backend/app/auth/` | Passwords, tokens, sessions, throttle, request dependencies |
| `backend/app/api/auth.py` | Setup, login, logout, password, API key routes |
| `backend/app/api/mcp.py`, `backend/app/mcp/` | MCP endpoint for AI agents: Create and editor tools (ADR 0035) |
| `backend/app/slots.py` | Quarter-slot constants and helpers |
| `backend/app/security_headers.py` | CSP and other headers |
| `backend/alembic/versions/` | Migrations; 0001–0005 upstream, 0006+ StitchHaven |
| `frontend/src/components/AuthGate.tsx` | Setup / sign-in / app switch |
| `frontend/src/lib/api.ts` | All API calls (`apiFetch` adds CSRF) |
| `frontend/src/lib/db.ts` | Dexie offline cache |
| `unraid/stitchhaven.xml` | Unraid template |

## 3. Data

- Grid layers and progress are separate tables; a re-import never touches progress.
- Grid cells are uint16 little-endian palette indices (0 = empty). Fractional stitches:
  `layer_half` + `layer_half_dir`, and 4 quarter slots per cell in `layer_slots`
  (order TL, TR, BL, BR). Progress is one bit per cell per layer, one bit per slot.
- Progress sync: the client sends idempotent ops (`layer`, `index`, `stitched`) with
  its last known version; the server applies them, logs a `progress_events` row
  (with `device`, `source`, `counts_for_today`) and returns ops it missed.
- Daily stats are computed from events, never stored as totals.
- Backups: one JSON document for the whole instance (`GET /api/backup`), daily copies
  in `/config/backups` (14 kept).

## 4. Security

See `SECURITY.md`. In short: login on every API route except health and auth, CSRF on
changes, Argon2id passwords, hashed session tokens and API key, audit log, CSP.

## 5. Build and release

- CI (`.github/workflows/ci.yml`): backend lint, types, tests; frontend type check and
  build; Docker image build + e2e tests against it.
- `edge.yml`: every push to `main` publishes `ghcr.io/dannyelson82/stitchhaven:edge`.
- `release.yml`: a `vX.Y.Z` tag publishes `:X.Y.Z` and `:latest` (amd64 + arm64).
- `privacy.yml`: blocks personal infrastructure details in new commits.
