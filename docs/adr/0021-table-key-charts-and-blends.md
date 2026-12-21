# 0021: Charts with a table key, blends in the import

- Status: accepted
- Date: 2026-12-20
- Extends: [0016](0016-flosscross-pdf-reader.md)

## Context
The owner's Kraken: a PCStitch chart, re-saved by text recognition (ABBYY FineReader):
- 350 × 350 squares over 35 pages, which overlap by 3 squares;
- the symbols are characters of one font, often written in runs ("kkkkAkk…");
- the key is a table, "Symbol | Strands | Type | Number | Color", with 13 blends,
  each with two numbers and two names stacked in its row;
- a few grid lines are missing, and ruler labels at the ends of narrow pages are
  pushed inwards.

Type A reads the size but leaves the blends and some symbols unrecognised (104 entries
for 53 threads). The import also had no way to carry a blend to the saved chart, though
charts can hold one (`PaletteEntry.blend_code`).

## Decision
1. The FlossCross reader's font path is made general, with no change for FlossCross
   files:
   - one square per **character**, not per piece of text;
   - the symbol font is the one with the most characters in pieces of text without
     spaces;
   - a key page with "Strands" or "Type" columns is read as a table; each row runs
     halfway to the symbols above and below it, so a blend's two lines belong to its
     symbol;
   - the lattice is widened to cover every symbol;
   - ruler numbers count only just outside the grid (not a page heading), and labels
     at the ends of a ruler are trusted last.
   If reading by font finds no chart, the reader falls back to pictures (ADR 0019).
2. `detect_symbol_key_chart` runs this reader without the FlossCross check. The import
   asks it for a second opinion only when type A reports unrecognised symbols, and
   takes its answer only if it matched every square (confidence 1.0). None of the six
   reference PDFs is affected: type A reads them without unrecognised symbols, or not
   at all, and this reader takes none of them.
3. Blends: `TypeAPaletteEntry.blend_code` and `ImportPaletteEntry.blend_code`. The
   colour is halfway between the two threads and the name is "first + second". Saving
   writes `blend_brand`, `blend_code` and one strand of each. The import screen shows
   "823 + 3799". Pattern Keeper lists a blend under its first thread, which is the
   entry's `code`, so the thread-swap matching (ADR 0018) works unchanged.

## Consequences
- The Kraken reads at 350 × 350 with every square matched, and all 53 threads (13 of
  them blends) have exactly the stitch counts Pattern Keeper shows. The one-step
  import with its progress file and phone photos finds no swaps and no stitches,
  which is right.
- The ghosts (ADR 0016) and Dragon (ADR 0019) charts read as before.
