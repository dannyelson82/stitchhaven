# 0029: Create mode — readable lettering, and versions made side by side

- Status: accepted
- Date: 2026-12-21

## Context
The owner's poster at 450 × 500 stitches and 100 colours: in Beginner and Classic
designer the small line "WHO YOU GONNA CALL?" was unreadable and "NEW YORK CITY" became
"NEW YURK LITY"; the tiny building labels disappeared. Thin strokes were averaged with
the background into a third colour, then merged away by the tidy-up. The three
versions took about 8 minutes, one after another, using one CPU core.

## Decision
- **Lettering** (`app/create/text.py`): the text reader already bundled for imports
  (RapidOCR, CPU) finds lines of text; a line counts if it reads as at least two letters
  or digits with confidence 0.85 or more (this drops false hits on a portrait and the
  swans). Each line is sampled 8 × 8 times per stitch from the full-size picture and
  split into its two colours; a stitch is a letter stitch when 35 % or more of it is
  letter. Split stitches get one of the two colours exactly; all text stitches are
  protected from the tidy-up. Lines that aren't mostly two colours are only protected.
  The report says how many lines were kept and, when the smallest capitals are under 5
  stitches tall, what width would make them clear.
- **Speed**, with exactly the same charts (checked stitch by stitch on the owner's 7
  pictures × 3 versions × 2 colour settings):
  - colour matching (ΔE2000 to every palette colour) is done in pieces spread over all
    cores (`app/create/lab.py`); a cheaper shortlist was tried and rejected because it
    changed 0.7–4 % of stitches;
  - small-patch merging finds each patch's stitches in one pass instead of searching
    the whole chart per patch;
  - the versions are made side by side in three worker processes
    (`app/create/versions.py`), reused between requests.
    `STITCHHAVEN_CREATE_PARALLEL=false` makes them one after another.
- Measured on the poster (6 cores): about 8 minutes before, 49 s now in the app.

## Consequences
- While versions are being made, Create uses all the server's cores for up to a minute.
  The workers stay in memory (about 200 MB each) once started.
- Letters under about 3 stitches tall still can't be read; they come out as clean bars
  in the letter colour, and the report suggests a width.
