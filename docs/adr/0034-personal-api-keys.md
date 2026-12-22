# 0034: One API key per person

- Status: accepted
- Date: 2026-12-22

## Context
Phase 0.11 adds an MCP endpoint that gives AI agents full access to Create and the
editor (the owner asked for that), signed in with the API key. The API key came from
the single-user design (ADR 0002): one key for the whole server, stored in `app_meta`,
that acted as the first admin. Since accounts (ADR 0011) that is a hole: any signed-in
person could create the key (`POST /api/auth/api-key` only needed a password session)
and use it to read and change the first admin's charts.

## Decision
- Table `api_keys` (migration 0010): at most one key per person, stored as SHA-256 with
  a short hint. A key acts as its owner, never with admin rights, so it sees only
  their charts (`app/ownership.py`). It still can't change passwords, keys or sessions.
- A disabled account's key stops working. Last use is recorded (at most hourly).
- Keys are accepted in `X-Api-Key` (as before) or `Authorization: Bearer` (what MCP
  clients send).
- The old server-wide key, if there is one, becomes the first admin's own key, so
  nothing using it breaks.
- **Settings → API key for AI agents**: create, replace, remove; the key is shown once.

## Consequences
The routes keep their paths (`/api/auth/api-key`) but now work on your own key.
