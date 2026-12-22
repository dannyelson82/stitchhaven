# Security

## Reporting a vulnerability

Please **do not open a public issue.** Use GitHub's private vulnerability reporting:
the "Report a vulnerability" button on this repository's Security tab.

## Threat model

StitchHaven runs on a home server and is reached over the local network or a private
VPN (Tailscale). Some people will put it behind a reverse proxy on the internet; the
defaults must keep them safe. It holds people's charts (often bought, copyrighted
files) and their stitching history.

We protect against:
1. Someone on the network (or the internet, if exposed) reading or changing charts
   without signing in.
2. A malicious PDF or image harming the server (code execution, huge files, writing
   outside the data folder).
3. Leaking passwords, session cookies or the API key.
4. Bugs destroying progress (treated as a security concern: see "Data safety").

Out of scope: an attacker who already has root on the server.

## Authentication (ADR 0002, 0005)

- **Login required** for every API route except `GET /api/health`,
  `GET /api/auth/state`, `POST /api/setup` and `POST /api/auth/login`. No default
  credentials. Until the admin is created every protected route returns
  `409 setup_required` and the app shows the setup screen; only one admin can be
  created. Finish setup before exposing StitchHaven.
- Passwords: Argon2id, minimum 10 characters.
- Sessions: random 256-bit tokens, stored as SHA-256. Cookie `sh_session`: `HttpOnly`,
  `SameSite=Lax`, `Secure` over HTTPS. 30-day sliding expiry (setting
  `STITCHHAVEN_SESSION_IDLE_DAYS`). Changing the password signs out other devices;
  "Sign out on all devices" in Settings.
- Login throttling: exponential delay per username and per IP after 3 failures;
  throttling events go to the audit log.
- API keys (`sth_…`): one per person (ADR 0034), 32 random bytes, shown once,
  stored as SHA-256, sent in `X-Api-Key` or `Authorization: Bearer`. A key acts as its
  owner and sees only their charts, never with admin rights; it can't change passwords,
  API keys or sessions, and stops working when the account is disabled. (Before ADR
  0034 there was one key for the whole server that acted as the first admin, and any
  signed-in person could create it.)
- `/mcp` (ADR 0035) uses the same keys as `Authorization: Bearer` and the same
  `require_user` check; requests with another site's `Origin` are refused. Agent edits
  are audited like the editor's and never clear marked stitches without
  `allow_progress_loss`.
- Client IP comes from the socket; `X-Forwarded-For`/`X-Forwarded-Proto` are believed
  only from addresses in `STITCHHAVEN_TRUSTED_PROXIES`.
- No local-network login bypass and no two-factor login for now (ADR 0002).

## Web protections

- CSRF: state-changing requests made with a session cookie need the `X-CSRF-Token`
  header matching the `sh_csrf` cookie (double submit). API-key requests carry no
  cookie and are exempt.
- Headers: `Content-Security-Policy` (self only; the one inline script is allowed by
  hash), `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`,
  `X-Frame-Options: DENY`; `Cache-Control: no-store` on API responses.
- The OpenAPI schema is only for signed-in users; there is no Swagger page (it would
  load a third-party script).
- Input is validated with Pydantic; auth bodies reject unknown fields.

## Files

- Uploads have a size limit (`STITCHHAVEN_IMPORT_MAX_UPLOAD_MB`, default 40). PDFs are
  parsed by PyMuPDF/pdfplumber; nothing embedded in a file is ever executed.
- The source file is deleted after import unless the user keeps it.
- The app writes only inside `/config`. The container runs as `PUID`/`PGID`
  (Unraid default 99/100), not root.

## Audit log (ADR 0003)

Recorded: admin created, login success, login throttled, password changed, all
sessions revoked, API key rotated/removed, backup restored, pattern deleted.

## Secrets and privacy

- Never logged: passwords, cookies, `Authorization`, `X-Api-Key`, `X-CSRF-Token`.
  Uvicorn's access log is off.
- No calls to third-party services. Local AI (later phases) talks only to the server
  the admin configures; cloud providers stay off unless the admin turns them on.

## Data safety

- Progress is stored separately from the chart; re-imports never overwrite it.
- Every mark is an absolute "stitched / not stitched" change, applied in the order the
  server receives it and kept in the progress log, so devices that were offline catch
  up without losing each other's marks.
- Daily automatic backups (14 kept) in `/config/backups`; a restore is written to the
  audit log.
