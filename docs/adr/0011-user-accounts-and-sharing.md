# 0011: User accounts, invite links and sharing charts

- Status: accepted
- Date: 2026-12-19

## Context
Until now StitchHaven had one account: the admin made on first start (ADR 0005). The
owner asked for user accounts before phase 0.7, with private libraries plus sharing,
and both ways of adding people: the admin adds them, or sends an invite link. This
moves part of roadmap 0.11 ("multi-user progress if wanted") forward.

## Decision
1. **Private libraries.** Each chart, Create design and import job has an owner
   (`owner_id`, which already existed). `require_user` puts the signed-in person in
   the database session (`session.info`), and `app/ownership.py` adds an owner filter
   to every ORM query on those tables (`with_loader_criteria`), including
   `session.get` and relationship loads. Inherited routes stay private without being
   rewritten; a chart that isn't yours answers 404, like one that doesn't exist.
   New rows get the signed-in person as owner automatically (`before_flush`).
   Rows with no owner (from before accounts, or the demo chart) belong to admins, and
   the first admin claims them at setup and at startup.
2. **Per-person data:** progress, parked threads, unpick flags, timer sessions and
   stats follow the chart, so they're private too. Stash, symbol memory and settings
   were already per person. The thread catalogue and its calibration, import recipes
   and the fabric list stay shared by everyone on the server.
3. **Sharing gives a copy.** "Share with…" makes a new chart owned by the other
   person: same grid and palette, empty progress, marked `shared_by` / `shared_from`.
   Nothing either person does changes the other's chart. This is the simplest way to
   meet "each keeps their own progress" without changing the progress tables (keyed
   by chart); a later edit by the sender doesn't reach the copy.
4. **Admins** (`users.is_admin`) see Settings → People: add a person with a first
   password, set a new password (signs them out everywhere), make or remove admin,
   disable (signs them out, keeps their charts), remove (their charts are deleted, or
   moved to the admin with "keep"). There is always at least one active admin, and an
   admin can't disable, demote or remove themselves. Full backup and restore hold
   everyone's charts, so they're admin-only. Every change is in the audit log.
5. **Invite links:** an admin makes a link (optional note, valid 1, 7 or 30 days).
   Only the token's SHA-256 is stored; the link is shown once. Opening it shows
   "Create your account"; the person picks a username and password, gets a normal
   (non-admin) account and is signed in. Each link works once and can be cancelled.
   Checking and using links is throttled per IP like sign-in.
6. **No self sign-up** without a link, and no email: StitchHaven never sends mail.

## Consequences
- The API key still acts as the first admin's account, but without admin rights.
- Usernames of active accounts are visible to every signed-in person (for "Share
  with…"); fine for a household server.
- To undo: drop migration `0008_user_accounts`, remove `app/ownership.py`,
  `app/api/people.py`, the `ownership.scope` line in `app/auth/deps.py`, and the web
  `ShPeoplePanel`, `ShShareChoices` and invite screen. Charts keep their `owner_id`.
