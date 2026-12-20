# 0015: Engine D, charts from photos and scans (without AI)

- Status: accepted
- Date: 2026-12-20

## Context
SPEC §5.3 asks for a reader for photos, scans and image-only PDFs, where every step can
be done by hand and AI only speeds things up (phase 0.10). This ADR covers steps 1-5:
normalise, find the page, find the grid, cut squares, group them. The legend (step 6)
and the review gallery (step 8, beyond what the wizard already has) come next.

## Decision
1. **Where it runs:** pictures always go to engine D; PDFs only when none of the vector
   engines recognised them *and* the first page has no text and almost no drawn lines
   (a scan). The result fills the existing import wizard as detection type "D", with
   empty DMC codes, a picture of each symbol, and unsure squares marked. Nothing is
   saved until the user confirms. OpenCV (headless) is the only new dependency.
2. **Page:** the largest bright four-sided region (Otsu threshold, convex hull) is
   straightened with a perspective warp; scans and screenshots skip this.
3. **Grid:** dark pixels (adaptive threshold) plus boundaries between colours; long thin
   openings keep only line-shaped pixels. The lean of each axis is found by testing
   shears, each line is then followed in 6 strips and fitted with its own position and
   lean (so slightly curved photos don't drift), and squares are cut between their four
   real corners. The grid is the longest run of evenly spaced lines (up to two missed
   lines in a row are put back), then the longest run of lines that are really drawn
   across it, so page edges and key tables don't extend it. If the two axes disagree on
   the square size, the size that gives the bigger grid both ways wins.
4. **Light:** the paper around the grid is sampled and a smooth surface fitted to it;
   dividing by it removes shading and colour casts without touching coloured areas.
5. **Grouping:** each square's background is read from its edge ring, its ink is what
   differs from the background. Colour charts (more than 15 % non-paper squares) are
   grouped by background colour, and a colour is split by symbol only when two clearly
   different symbols each appear often. Symbol charts are grouped by ink shape: soft
   ink, centred on its own ink (whole pixels), with the average symbol removed, then
   strict leader clustering (0.9) and a merge of groups whose average pictures match
   ≥ 0.95 allowing a 2-pixel shift. Measured on drawn photos: the same symbol scores
   ≥ 0.97 and the most alike different symbols ≤ 0.93.
6. **Unsure squares:** close to two groups, far from all, faint ink, a close call
   between two same-colour threads, or a one-off colour group folded into its nearest
   colour.
7. **Test pictures are drawn** (`backend/tests/synth_chart.py`): pages with known
   answers, then photographed with perspective, uneven light, blur, noise and JPEG.
   No real charts or photos in the repo.

## Consequences
- On the drawn test set (10-30 symbols, symbol, colour-with-symbol and colour-only
  charts, flat and photographed): every square right, lookalikes like ♣/♧ marked
  unsure rather than wrong; 1-7 seconds per page on the server CPU.
- Needs about 20 pixels per square; below that a warning asks for a closer photo.
- A near-white thread printed without a symbol is indistinguishable from fabric.
- Multi-page charts, the legend (Tesseract) and real-photo checks are still to do.
