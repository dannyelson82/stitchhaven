# 0036: Free test charts replace the six inherited PDFs

- Status: accepted
- Date: 2026-12-22

## Context
CrossStitchHelper keeps six real chart PDFs in `fixtures/` (five DMC charts, one
LaserArtsDesigns chart) and many tests read them. They are copyrighted, and the owner's
rule is "no copyrighted charts in the repo". OWNER-TODO 6 offered (a) keep them or (b)
remove them; the owner chose: "remove copyrighted material and replace with public
domain or free materials".

## Decision
- **Removed from the repo:** the six PDFs. Exact copies are in the private test folder
  under `upstream-fixtures/<name>/` (path in LOCAL_NOTES.md). Their measured notes stay
  in `fixtures/README.md`.
- **Free charts instead:** `backend/app/fixtures_free/` draws four small PDFs that copy
  each reader's structure (type A; type C with an overlay page; type C "framed" trap
  case with symbols, per-square frames and one thread off its key colour; type E with
  picture tiles), from one made-up picture. They are CC0 and committed in
  `fixtures/free/`. The code that draws them is the ground truth;
  `tests/test_free_fixtures.py` checks every square, stitch and warning, and that the
  committed files match the code.
- **Inherited tests:** the paths now point at `tests/upstream_fixtures.ROOT`
  (`$STITCHHAVEN_TESTCHARTS/upstream-fixtures`), and the tests that need the real files
  carry `@upstream_fixtures.needed`, so they're skipped when the copies aren't there (CI)
  and run on vibe-code-haven. Changes are one marked line each.
- **e2e tests** use the free charts, with their own expected numbers.
- **Git history** still has the six files, as CrossStitchHelper's public history does.
  Removing them from history would need a force push to main, which isn't allowed;
  it's offered to the owner instead.

## Consequences
- CI no longer checks the real files; run the full suite with `STITCHHAVEN_TESTCHARTS`
  set (the `verify-extraction-fixtures` skill says so) before calling an engine change
  done.
- Found while drawing the type A chart: the type A reader's DMC table
  (`app/dmc_colors.py`) has only 33 codes, so real exports with other threads get
  "unknown". The free chart uses those 33; widening the table is a separate change.
- Undo: restore the files from history (`git checkout <old commit> -- fixtures/`) and
  drop the `needed` marks.
