# 0002: Authentication model

- Status: accepted
- Date: 2026-12-19

## Context
CrossStitchHelper has no login: anyone who can reach it can read and change every
chart. SPEC.md §7 asks for the Haven model (ReelHaven ADRs 0006, 0011, 0012, 0013):
first-run admin, session login, an API key for scripts, an audit log. The owner reaches
the server remotely over Tailscale, not from the same LAN (LOCAL_NOTES.md).

## Decision
- Login is required for every API route except `GET /api/health`,
  `GET /api/auth/state`, `POST /api/setup` and `POST /api/auth/login`. The built web
  app itself (HTML, JS, icons, manifest) stays public so the login page can load.
- Passwords: Argon2id (argon2-cffi), minimum 10 characters, no other rules.
- Sessions: random 256-bit tokens in an `HttpOnly`, `SameSite=Lax` cookie (`Secure`
  over HTTPS, directly or via a trusted proxy). Only SHA-256 hashes are stored.
  30-day sliding expiry; "Keep me signed in" off makes it a browser-session cookie.
  "Sign out everywhere" and password change revoke other sessions.
- CSRF: double-submit token (readable `sh_csrf` cookie echoed in `X-CSRF-Token`) on
  every state-changing request made with a session cookie.
- Login throttling: exponential delay per username and per IP after 3 failures (in
  memory), logged to the audit log.
- API key (`sth_` + 64 hex chars), shown once, stored as SHA-256, sent in `X-Api-Key`.
  It can read and change charts but not security settings (password, API key,
  sessions).
- Client IP: from the socket, or from `X-Forwarded-For` only when the peer is listed in
  `STITCHHAVEN_TRUSTED_PROXIES`. Uvicorn's own proxy-header handling and access log
  are turned off so this is the only place it is decided.
- **No local-network bypass** in this phase (SPEC.md calls it optional; the owner isn't
  on Tower's LAN, so it would add risk for no benefit). Can be added by a new ADR.
- No two-factor login for now (home-network tool, same as ReelHaven ADR-0032).
- OpenAPI schema only for signed-in users; no Swagger page (it loads a CDN script).

## Consequences
- Inherited tests run through a signed-in test client (`tests/conftest.py`).
- The offline PWA keeps working: the service worker caches the app shell, and the
  IndexedDB queue replays marks once the session is valid again.
- One admin account. `owner_id` stays nullable, so separate people can come later
  (open question in SPEC.md §12).
