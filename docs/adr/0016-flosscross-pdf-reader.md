# 0016: Reader for FlossCross PDF charts

- Status: accepted
- Date: 2026-12-20

## Context
The owner's first real test chart is a FlossCross "Pattern Keeper" PDF export
(FlossCross is a free online chart designer). None of the inherited readers take it:
type A expects WinStitch/MacStitch's "Floss Used for …" key, and types B/C/E look for
other structures. Measured on that file (kept outside the repo):
- creator `flosscross - 129`, producer jsPDF; one 150 × 150 grid page and a key page;
- every square is one character of the embedded symbol font (one span per square), drawn
  over a lattice of thin lines (bold every 10) inside a frame a little outside the grid;
- ruler numbers (10, 20, …) along the top and left, centred on every tenth line;
- the key page has columns "Symbol", "Number" (`DMC 310`) and "Name", the symbol in the
  same font as the grid;
- the font's characters don't map to unique letters: DMC 924 and 939 both come out as
  "o", and some come out as unreadable characters. Glyph ids are unique.

## Decision
1. A separate module, `app/flosscross_pdf.py`, tried before type A for PDFs. It only
   takes files whose creator starts with "flosscross" or that say "Produced using
   FlossCross", so other PDFs go to the inherited readers exactly as before (checked
   on the six reference PDFs).
2. Symbols are matched between grid and key by **glyph id**, never by extracted text.
3. The grid is the longest evenly spaced run of lines on each axis (this drops the
   frame); each square is the symbol whose centre falls in it.
4. Several grid pages are placed by their ruler numbers. If a page has none, the file
   is left to the other readers rather than guessed.
5. Colours come from the shipped thread table (`app/data/threads`, DMC and Anchor),
   which has newer DMC codes (08, 28, 3866) the old type A table lacks.
6. It returns type A's result, so the wizard, symbol previews and counts work unchanged
   (shown as type A, with a "Read as a FlossCross chart" note).

## Consequences
- The owner's chart reads with every square right (checked against the page), 25
  threads, in under a second.
- Half and quarter stitches, backstitch and knots in FlossCross exports aren't read
  yet: no sample has them. Multi-page placement is tested on made-up PDFs only.
- A test on the real file runs only when `STITCHHAVEN_TESTCHARTS` points at the test
  folder; CI uses made-up FlossCross-style PDFs.
