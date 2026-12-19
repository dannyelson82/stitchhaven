# Morning report: StitchHaven overnight run (19 Dec 2026)

The run stopped early because Claude's usage limit ran out.

## Phases
- **Phase 0.1 (foundation): built.**
  - Sign-in with a first-run admin account, security protections, an activity log, and
    storage for half and quarter stitches.
  - Unraid template, icon, README, security notes and user guide.
  - Checks: the Docker image builds and 239 backend tests pass.
- **Phase 0.2 (the approved look): partly built.**
  - Built: one finger marks and two fingers move, a lock, Undo always at the top, an amber
    highlight, filled marked stitches, Daylight and Evening themes, the
    Stitch · Create · Threads · Stats sections, a home page with a Continue card, welcome
    cards and help.
  - Not finished: updating the older automatic tests, and checking on iPhone and iPad sizes.
- **Phases 0.3 to 0.11:** not started.

Nothing is online yet: GitHub refused the upload (see below).

## Decisions
Listed in `decisions-log.md` and explained in `docs/adr/` 0001–0006.

## Waiting on you
See [OWNER-TODO.md](OWNER-TODO.md).

## First three things to do
1. Type `! gh auth refresh -h github.com -s workflow` in the Claude session and approve
   on GitHub. Then say "push StitchHaven".
2. Answer OWNER-TODO #6 (keep or remove the six inherited test PDFs).
3. Start a new session and say "continue StitchHaven".
