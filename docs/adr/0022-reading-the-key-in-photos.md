# 0022: Reading the chart's key in photos and scans

- Status: accepted
- Date: 2026-12-20
- Extends: [0015](0015-engine-d-photos-and-scans.md)
- Changes: SPEC §5.3 step 6 (Tesseract)

## Context
Engine D (ADR 0015) finds the grid in a photo or scan and sorts its squares into groups,
one per symbol or colour, but every group starts with no thread: the user types each DMC
number from the key. SPEC §5.3 step 6 asks for the key to be read with Tesseract.

## Decision
1. Text is read with **RapidOCR**, not Tesseract. RapidOCR is already in the image for
   Pattern Keeper screenshots (ADR 0018): it ships its models, works offline, needs no
   system package, and reads photos better. Tesseract stays unused.
2. Reading the key (`app/engine_d/legend.py`):
   - the grid (and three squares round it, for rulers) is blanked, and the rest of the
     picture is read;
   - each known DMC number found is one key row, and its name and colour come from the
     catalogue;
   - the row's symbol is the mark just left of the number, on the same line. A box drawn
     round it is removed (a hollow outline spanning the mark), or else its thin edge
     lines are peeled off;
   - a mark filled with one colour that isn't the paper's is a swatch.
3. Pairing key rows with groups:
   - symbol charts compare shapes. Both sides are cut to their ink, padded square (so ■,
     ▬ and ▮ differ), scaled to 24 × 24, blurred a little and correlated, allowing a
     one-pixel shift. A group's shape is the average of up to 25 of its squares;
   - colour charts compare colours (CIELAB);
   - a pairing is taken only when it is clearly better (by 0.03 or 5 ΔE) than every
     other free choice for both the group and the key row. Otherwise both stay empty;
   - a group the grouping split in two (part of it in shadow) may share its key row if
     the shapes match almost exactly, or the colours have the same hue;
   - when exactly one group and one key row are left, they pair (a white thread on white
     paper can't be measured).
4. The wizard is pre-filled as before. Warning `detection.d_key_read` says how many groups
   got a number. "Give each symbol its DMC code" still shows while any group has none.

## Consequences
- On 36 made-up charts (symbols, symbols on colour, colour blocks; 6–12 threads; flat
  and photographed), 257 of 259 groups get the right number, none a wrong one, and 2 are
  left empty.
- A key on another page or photo: a scanned PDF's later pages (up to 6) are searched
  when the first page's key doesn't name every group. On the Palette step, **Is the
  chart's key in another photo?** sends photos of the key to `POST
  /api/imports/{id}/key`. That reads the chart again with them, and fills only the
  symbols still without a number. Any grid on a key picture is blanked first, and a 1–2
  digit number counts only with a name after it.
- Not covered: keys whose symbol sits right of the number.
- The grid step no longer mistakes symbol strokes inside colour squares for grid
  lines: when one axis's spacing is a whole multiple of the other's, the bigger one is
  the grid.
- Known limit: on flat colour-block charts, large dark areas can hide grid lines, and
  the grid can come out a row or some columns short. See progress.md.
