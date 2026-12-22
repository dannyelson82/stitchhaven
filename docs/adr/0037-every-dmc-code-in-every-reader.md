# 0037: Every DMC code in every reader

- Status: accepted
- Date: 2026-12-22

## Context
The owner asked: "Widen the dmc list make sure all colors are supported in all
readers." The readers used three different DMC lists:

- `app/dmc_colors.py` (type A PDFs, OXS files): 33 colours, the ones met in the first
  test chart. Every other thread showed grey and was flagged "unknown".
- `app/dmc_catalog.py` (colour matching for type B/C and E PDFs, thread names for OXS,
  Pattern Maker and PCStitch files): 228 colours, plus six Light Effects colours and
  "438", which isn't a DMC colour. Pattern Maker files turned any other thread into a
  placeholder.
- `app/threads.py`'s shipped catalogue (photos and scans, FlossCross and
  colour-square PDFs, Pattern Keeper screenshots): all 525 stranded colours, but exact
  spellings only ("White", "1" or "DMC 310" missed).

No reader knew DMC's specialty threads.

## Decision
- **One lookup, `app/dmc_codes.py`:** turns what a chart prints into a DMC thread.
  It knows all 525 stranded colours (from the shipped catalogue) in the usual
  spellings, and the specialty lines:
  - Light Effects (E), Étoile (C), Satin (S) and Diamant (D), which DMC numbers after
    the closest stranded colour. There's no free colour list for them, so they take
    that stranded colour (or the inherited value for six Light Effects threads) and
    are marked approximate.
  - Diamant Grandé (G) and Rayon (30000 + the stranded number, discontinued) borrow
    the stranded colour the same way.
  - Variegated (48–126), Color Variations (4000s), Coloris (4500s), Metallic Pearl
    Cotton (5282, 5283), Tapestry wool (7000s) and specialty codes with no stranded twin
    (E130): known codes with no colour to borrow (grey unless the file gives one).
- **No copied specialty colour list.** The owner then asked for "all dmc colours not
  just the main 525". No openly licensed list of specialty colours exists: Stitchmate's
  terms forbid redistributing its thread data, Cross Stitch Generator states no licence
  (and has only white placeholders for the variegated lines), and DMC publishes no
  values. Offered measuring them ourselves, buying DMC's thread card, or asking
  Stitchmate; the owner chose to keep the approximate colours.
- **The inherited tables** gain the missing stranded colours from the shipped catalogue
  (their own values stay, so existing matches don't move) and fall back to the lookup
  for names and colours. "438" is removed. Changes to inherited files are small and
  marked.
- **Readers that read text** (photos and scans, Pattern Keeper screenshots) only take
  codes as printed. Words like "White" can be part of a name ("Antique White"), and a
  symbol misread as a letter would turn 310 into C310. So photos take specialty codes
  standing alone ("E321") that have a colour, and Pattern Keeper only the specialty codes the
  chart itself uses.
- Approximate colours keep the existing "approximate display colour" warning.

## Consequences
- Every DMC thread a chart names comes through with its code and a colour, or is
  clearly flagged.
- Type B/C colour matching now has the full stranded range to choose from (the new
  01–35 colours included) when a chart has no key codes.
- Undo: revert the marked lines; `app/dmc_codes.py` can stay unused.
