# 0008: Stitching comfort (parking, unpick, stats by day, gestures)

- Status: accepted
- Date: 2026-12-19

## Context
Phase 0.4 adds the tools people use while stitching. The storage for parking marks,
unpick flags, stitch sessions and per-person settings already existed (ADR 0004); this
phase decides how they behave and how stats count days.

## Decision
1. **Stats are worked out from the event history on every request** (`app/stats.py`),
   never stored as daily totals. A day runs from the person's **day ends at** time (0:00
   to 6:00, default 3:00) to the next, in their **time zone** (IANA name, saved on the
   server, taken from the first device that opens Settings). A day's count is marks
   minus unmarks; imported marks (`counts_for_today = false`) don't count.
2. **Finish estimate** = remaining ÷ (average per stitching day × share of the last 30
   days that had stitching). **Daily target** = remaining ÷ days left until the chosen
   date (inclusive). **Streak** counts back from today, or from yesterday if today has
   no stitching yet, so it isn't "lost" in the morning.
3. **Parking marks: one per colour**; parking a colour again moves it. Stored on the
   server; the tracker **polls every 3 s** while visible (and on returning to the app).
   Polling is simple and fast enough for "a few seconds"; a push channel can replace it
   with the phase 0.8 sync work.
4. **Unpick flags** mark full-stitch squares from the tracker (the API also takes the
   other layers). Clearing one is audited.
5. **Gestures.** Holding a finger still for 550 ms marks the 10×10 block between the
   thick lines (or unmarks it when it's all done). Once a pen is used, the pen marks and
   fingers only move, until the chart is reopened. A "lasso" is the existing rectangle
   selection.
6. **Work area** is a per-session view setting (not saved or synced): only squares inside
   the box can be marked.
7. **Quarter slots** (ADR 0004) are drawn as quarter squares in their corner and marked
   on the 1/4 layer by tapping that corner. Half stitches with a direction are drawn
   along their diagonal.
8. **Wake Lock** is requested automatically while a chart is open.
9. **Timer** sessions are stored in `stitch_sessions`; one can run per chart (shared by
   devices); its stitch count is the change in marked squares while it ran.

## Consequences
- Not done in this phase (simplest approach kept, see progress.md): rotate/mirror view,
  free-form lasso, the inherited Settings "keep screen on" switch was left as is.
- Polling costs one small request per 3 s per open chart; fine on a home server.
- To undo: remove `app/api/comfort.py`, `app/stats.py` and the web components
  `ShDayStats`, `ShStitchingDay`, `ShMinimap`, `useComfortMarks`, and the TrackScreen
  additions marked "phase 0.4".
