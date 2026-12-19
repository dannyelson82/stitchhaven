# 0005: First-run admin creation without a setup code

- Status: accepted
- Date: 2026-12-19

## Context
On first start there are no users. Whoever opens the app first creates the admin.
ReelHaven chose no setup code (its ADR-0013); the owner prefers the suites to behave
the same.

## Decision
- `POST /api/setup` works only while no user exists. A `setup_done` row (primary key)
  is inserted in the same transaction as the admin, so two racing requests can't both
  succeed.
- Until setup is done, every protected API route returns `409 setup_required` and the
  app shows the setup screen.
- The admin creation is written to the audit log.
- The README and the Unraid template say to finish setup before exposing StitchHaven.

## Consequences
- Simplest first run. An instance exposed to the internet before setup could be
  claimed by a stranger: documented, not prevented. A setup code can be added later by a
  new ADR.
