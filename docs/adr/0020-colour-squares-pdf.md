# 0020: PDF charts drawn as coloured squares with a colour key

- Status: accepted
- Date: 2026-12-20

## Context
Some designers export the chart as one filled square per stitch, in the thread's
colour, with the symbol drawn on top as a small picture. The key gives the thread
numbers next to swatches, and the swatches can be part of one picture. The owner's
single-page chart, made in Acrobat, has 43 × 36 squares and 11 threads. It is turned
down by every reader:
- type A and FlossCross: no symbol font;
- type B/C: symbol pictures on the page (its guard against picture charts), and the
  border it finds is the backstitch table;
- type E: not a picture grid.
Loosening type B/C's guards would risk the six reference PDFs.

## Decision
1. A separate module, `app/colour_squares_pdf.py`. It is tried **after every other PDF
   reader** (before engine D, which only takes scans), so files they read are
   untouched.
2. Grid: the filled squares of the most common size, on exactly one page (several
   pages aren't read this way yet). Where stitch 1 is comes from the ruler numbers.
   The size is the stated stitch count ("43w x 35h"): the chart page's own figure
   first, never smaller than the stitched squares (the owner's file says 35h for 36
   rows, and its cover says 42w).
3. Key: every DMC number on the pages with a swatch just to its left. The swatch's
   colour is sampled from the rendered page, so a filled square and a picture work
   alike; a white swatch is its border. Only the swatches lined up in one column count
   (this skips a backstitch key's coloured lines).
4. Each square takes the key thread with the nearest swatch colour, within an RGB
   distance of 60; other squares are reported. A square without a symbol picture is
   empty when the chart has symbol pictures.
5. It returns type A's result, like the FlossCross reader, with its own notes
   ("Read from the chart's coloured squares").

## Consequences
- The owner's chart reads at 43 × 36 with all 11 threads, and each thread's count
  equals the number of squares of its colour on the page.
- Matching by colour is only as good as the swatches. Two threads with nearly the same
  colour could be confused, so the note asks for a check of the Palette step.
- Multi-page charts drawn this way, and backstitch, aren't read yet.
