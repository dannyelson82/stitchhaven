# 0009: Threads and colour (catalogue, calibration, P3, stash, shopping)

- Status: accepted
- Date: 2026-12-19

## Context
Phase 0.5 (addendum §3): store thread colours as Lab, let the owner correct them against
a real card, draw them well on iPhone/iPad, and add the stash, shopping list and brand
converter. The storage tables came with phase 0.1 (ADR 0004).

## Decision
1. **Data:** stitchx's DMC and Anchor lists and its DMC ↔ Anchor table (ISC), converted
   to Lab by a script and shipped as CSV in `backend/app/data/threads`. Loaded into
   `thread_catalogue` at startup (and on first use); master values are refreshed from the
   files, calibration is never overwritten.
2. **Calibration is per server, not per person.** One household, one set of real
   threads; corrections are stored on the catalogue row with who and when, mirrored to a
   CSV plus changelog in the data folder.
3. **Corrections apply at read time:** the server swaps in the calibrated colour (and
   its P3 value) when it sends a palette, so every chart, old and new, follows without
   rewriting stored charts. Uncalibrated threads keep the chart's own colour.
4. **P3:** canvas `colorSpace: "display-p3"` and CSS `color(display-p3 …)` where the
   screen supports it; only calibrated threads carry a P3 value (uncalibrated colours
   come from sRGB data, so P3 adds nothing for them).
5. **Shopping list** = per thread, sum of each chart's remaining need (unrounded skeins)
   minus the stash, rounded up once. Thread model from stitchx (1 in per cross at
   14-count, 2 strands), waste % setting (default 20 %), skein lengths per brand.
6. **Converter:** table entries first, with ΔE2000 shown; nearest colour when there's
   no entry. Only DMC and Anchor for now.

## Consequences
- Thread names come from the data (English), also in the French interface.
- Backstitch length and the second thread of blends aren't in the shopping list yet.
- The stash is per person (owner id); calibration is shared.
- To undo: remove `app/api/threads.py`, `app/threads.py`, `app/colour.py`,
  `app/shopping.py`, `app/data/threads`, the `calibrated_palette` call in
  `app/api/patterns.py`, and the web `ShThreadsScreen`, `shColour.ts`, `shThreads.ts`.
