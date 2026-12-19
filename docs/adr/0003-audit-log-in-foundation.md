# 0003: Audit log from the first release

- Status: accepted
- Date: 2026-12-19

## Context
SECURITY.md needs login lockouts and destructive actions recorded from the start
(same reasoning as ReelHaven ADR-0010).

## Decision
An `audit_log` table (time, actor, action, target, JSON detail) and an
`audit.record(session, actor, action, target, detail)` helper ship in phase 0.1.
Recorded now: admin created, login success, login throttled, password changed,
sessions revoked, API key rotated/removed, backup restored, pattern deleted. A viewing
page comes later (Settings).

## Consequences
- Security events are kept from day one; the entry is committed in the same
  transaction as the action, so an action never happens without its entry.
- New destructive features must add an `audit.record` call.
