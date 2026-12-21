# 0024: One chart from several photos

- Status: accepted
- Date: 2026-12-21

## Context
Big charts don't fit in one sharp photo, and printed charts run over several pages.
The owner asked (PlanHaven, 20 Dec 2026) for several photos to be imported as one
chart. Each photo is taken from a different angle and distance, so joining them must
not assume the camera stayed still. Where photos overlap, the best view should win,
and the user must be able to fix a join.

## Decision
- Each photo is straightened and its grid found on its own, as for one photo: its own
  perspective, and its own lean and bend per grid line (ADR 0015).
- The squares of every photo are grouped together in one pass, so a symbol is the same
  group in every photo.
- Photos are placed by their squares alone (`app/engine_d/join.py`). For each pair, the
  position where the most stitched squares agree is taken. It must have at least 20
  agreeing squares and 90% of the overlap agreeing, and no other position may come
  close: a repeating border or a big single-colour area gives no join rather than a
  wrong one. The surest joins are made first.
- A photo that joins nothing is set to the right, outlined dashed. The user places it
  by row and column, or with arrows one square at a time. Moving a photo joins the
  chart again from what was read, without reading the photos again.
- Where photos overlap, each square is taken from the closest, most regular photo,
  away from that photo's edge, and read with certainty. Squares two photos read
  differently are marked unsure.
- A joined picture is built from each square's best view on even squares. The key,
  the symbol pictures and the symbol gallery (ADR 0023) work on it unchanged.
- A scanned PDF of several pages can be joined as it is. A page without a grid is used
  only to look for the key.

## Consequences
- Photos must be taken the same way up. A photo turned on its side reads its symbols
  turned, as different symbols.
- Pages that don't overlap aren't joined by themselves yet. Reading the ruler numbers
  on each page (10, 20, 30 …) would place them; that is left for later. Until then the
  user types where each page starts.
- Moving a photo after merging or splitting groups is refused: joining again would
  undo the merge. The user moves photos first.
