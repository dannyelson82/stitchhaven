# 0019: Older FlossCross charts with picture symbols

- Status: accepted
- Date: 2026-12-20
- Extends: [0016](0016-flosscross-pdf-reader.md)

## Context
An older FlossCross export (jsPDF 2.5, 2023) draws each square as a 32 × 32 picture of
its symbol, not as a character of a symbol font. The key shows separate copies of the
same pictures, next to a colour swatch, with "N", "Number", "Name" and "Stitches"
columns. The ADR 0016 reader found no symbol font and gave the file to type E, which
got the size right but couldn't tell the threads apart.

## Decision
1. If a FlossCross PDF has no symbol font, `app/flosscross_pdf.py` reads its pictures.
   Grid and key symbols are matched by a **fingerprint of the picture's pixels**
   (SHA-1), the picture counterpart of ADR 0016's glyph id: exact, never by
   resemblance.
2. A picture grid page is the most common square picture size on the page, with at
   least 100 of them; the lattice is where those pictures sit, not the drawn lines
   (the outer edge is a box, so line finding drops a column).
3. Key rows: the symbol picture in the leftmost column, then the number and name on
   its line. The swatch and the stitch count are skipped.
4. "BLANK" and "White" in a key mean DMC's white, `blanc` (applies to both kinds of
   FlossCross file).

## Consequences
- The owner's 200 × 200 chart with 116 threads reads with every square matched. Every
  thread's count equals the key's, and the picture drawn from the result shows no seams
  between its 13 pages.
- Font-symbol FlossCross files and other PDFs are read exactly as before.
