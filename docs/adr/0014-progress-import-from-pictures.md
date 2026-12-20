# 0014: Importing progress from screenshots and paper chart photos

- Status: accepted
- Date: 2026-12-20

## Context
Addendum §7 asks for one progress importer with an adapter per app, a per-colour count
check, an alignment screen, one undoable step, and history labelled by source and not
counted as "today". File adapters (Pattern Keeper, Markup R-XP, Cross Stitch Saga,
StitchHub, Evenweave) may only be built once real sample files exist; there are none
yet (OWNER-TODO 7). Screenshot and paper-chart import don't need samples.

## Decision
1. **Sources list** (`app/progress_import/sources.py`, `GET /api/progress-import/sources`):
   screenshot and paper are available; the five app files are listed as "coming later".
2. **The user places four corners** on the picture (fractions of its size, in order
   top-left, top-right, bottom-right, bottom-left) and says which rows and columns of
   the chart they enclose (the whole chart by default). The server maps the unit square
   onto those corners with a homography, so a tilted photo works as well as a straight
   screenshot, and samples a 5×5 patch in the middle of every square (grid lines left
   out). Pictures are read up to 4096 px on the long side.
3. **Screenshot rule:** a finished square is mostly covered by something that isn't the
   page background; an unfinished one shows the background with a small symbol. The
   background is the commoner colour inside squares that show a symbol (so dark mode
   works), and the cut is measured per picture (Otsu, kept within 0.55-0.85 coverage).
   Works whether the app fills with the thread colour or one grey.
4. **Paper rule:** only the lightest half of each square is looked at (ink ignored); a
   finished square's paper is tinted away from the plain paper colour, measured per
   picture. Needs a black-and-white symbol print.
5. **Alignment:** for screenshots the server suggests a shift of up to 2 rows/columns
   when the fill colours clearly match the chart better that way (a page join off by
   one is the usual cause). The user can move the result square by square and type the
   other app's per-colour counts to compare.
6. **Nothing is saved by the analysis.** The app sends the result as one progress change
   with `source: "import:<source>"` on `POST /patterns/{id}/progress`. Such changes are
   stored with that source and `counts_for_today = false`, are left out of the activity
   history and today's count, and don't move the last-stitch marker. Undo sends the
   same squares unmarked with the same source. Only squares not already marked are
   added; nothing is unmarked by an import.

## Consequences
- Works for any app that shows finished stitches as filled squares, without reading its
  files, and never touches encrypted or copy-protected charts (addendum §7).
- Small or busy screenshots can be off by a square: the shift buttons and the count
  check are there for that, and unsure squares are shown and can be left out.
- File adapters plug into the same check-and-add screen when samples arrive.
