# StitchHaven roadmap (revised 19 Dec 2026)

This replaces the phase table in section 10 of the November `SPEC.md`. Everything
else in `SPEC.md` still stands unless `SPEC-ADDENDUM-2026-12.md` says otherwise.

**What changed from November:** Create mode (image → DMC pattern) is now part of
StitchHaven. The chart storage changes come first, because the tracker and Create mode
both depend on them. Stitching comfort features move earlier, because research showed
they are what stitchers value most. Photo/scan chart import (engine D) and local AI move
later: they are the hardest parts and nothing else waits on them.

## Rules for every phase

- Each phase ends with a working, deployable Docker image and a short note in
  `docs/plans/progress.md` saying what was done, what was skipped and why.
- Each phase has a **Done when** list. A phase isn't finished until every item passes.
- Each phase ends with the **manual device check** on a real iPhone and iPad (the owner
  does this): install to home screen, mark offline, reconnect and sync, pinch/pan on the
  largest test chart.
- Stop at the end of each phase and report back. Don't start the next phase without the
  owner saying so.
- Keep upstream CrossStitchHelper code changes small and well-marked so later upstream
  fixes can still be merged. New features go in their own folders where possible.

---

## 0.1 Fork, foundation and chart storage

- Everything from November's 0.1: import the repo, rename, `NOTICE`, GPL-3.0 ADR, Haven
  repo layout, `uv`, CI (lint, types, tests, image to GHCR), Unraid template, icon,
  port 7373, auth, first-run setup, audit log.
- **Chart storage additions** (Addendum §2): ADR, then Alembic migrations for
  fractional stitch slots with direction, blends, the shared thread catalogue, fabric per
  chart, parking marks, unpick flags, event source/device, last-stitch marker, sessions,
  multiple source files per chart, designs and design versions, stash, symbol memory,
  user settings.
- Browser offline cache (Dexie) updated to match.

**Done when**
- All inherited CrossStitchHelper tests pass.
- Migrations run up and down cleanly on an empty database and on the demo pattern.
- A test chart with a 3/4 + 1/4 of different colours in one square saves, reloads and
  tracks each part separately.
- Image builds in CI and runs on the owner's Unraid server at port 7373 behind login.

## 0.2 Suite look and the approved screens

Build the approved design (Addendum §1, design canvas linked there).
- Four sections: Stitch, Create (placeholder for now), Threads (placeholder), Stats.
- Home with the Continue card, sync status, Add a chart / Create a pattern.
- Tracker layout: iPhone key strip + 5 tools; iPad sidebar key + toolbar.
- Gestures: one finger marks, two fingers pan/zoom, always. Lock button. Undo always on
  screen.
- Highlight = dim the rest + outline the chosen stitches (must work on DMC 310).
- Marked stitches fill with thread colour; symbols stay visible (toggle).
- Evening dark theme for the chart itself + Daylight theme.
- First-open walkthrough (3 cards), "How it works" page, help (?) on every screen.

**Done when**
- Screens match the design canvas closely on iPhone and iPad.
- No accidental marks while pinching or panning (test: 50 pinch/pans on the largest chart,
  0 marks).
- Highlighting 310 on the dark theme is clearly visible.

## 0.3 Formats and backups

- OXS import and export (full, fractional with slots, backstitch, knots, palette).
- Pattern Maker XSD and PCStitch PAT import (from stitchx).
- `.stitchhaven` backup file (Addendum §2) export and import.
- Import check screen: confirm size, page overlap, key; missing-colour warning; pick a
  symbol's thread from the key page; multi-file import into one chart; add stitch-along
  parts later.

**Done when**
- Round trip OXS → StitchHaven → OXS keeps every stitch, including slots, backstitch and
  knots.
- Round trip `.stitchhaven` export → import into an empty server gives an identical chart,
  progress and history.
- A 3-file PDF chart imports into one project; a later "part 4" file adds to it without
  changing existing progress.

## 0.4 Stitching comfort

- Parking marks with corner + jump-back list; auto-jump to next colour after finishing one.
- Unpick flags.
- Drag to mark runs across page breaks; long-press to fill a 10×10 block; lasso "mark
  area done".
- Restricted work area (only mark inside a box), minimap, centre lines, diagonal guides,
  rotate/mirror view, custom grid colours.
- Last-stitch marker, Continue card jumps there.
- Stats: today / overall / per colour left, month view kept forever, "day ends at"
  setting, finish-date estimate, daily target for a chosen date, sessions + timer,
  optional streak.
- Screen Wake Lock while stitching. Apple Pencil: pen marks, finger pans.
- Backstitch, French knot and fractional slot tracking in the tracker.

**Done when**
- Stats for a day stitched past midnight land on the right day with "day ends at 3:00 am".
- Parking marks sync between iPhone and iPad within a few seconds.
- Backstitch segments can be marked one by one at close zoom.

## 0.5 Threads and colour

- DMC catalogue stored as Lab (Addendum §3), from the stitchx list, source recorded.
- Display P3 drawing on Safari (CSS `color(display-p3 …)`, 2D canvas
  `colorSpace: 'display-p3'`), sRGB fallback.
- Calibration screen ("match to my card") + full colour-card grid; corrections saved as a
  readable file; `COLOUR.md` + ADR.
- Stash (threads owned), combined shopping list across projects, skein estimates (waste %
  setting), brand converter.

**Done when**
- `COLOUR.md` explains the whole pipeline; ADR written.
- A calibrated correction changes the colour everywhere it is shown.
- Shopping list totals match the sum of each project's needs minus the stash.

## 0.6 Create mode: conversion

Addendum §4. Wizard steps 1–3: Image → Size & fabric → Pick a version.
- Image import with correct colour profile (iPhone Display P3 → Lab).
- Crop, optional background removal (CPU fallback; GPU later in 0.10).
- Size in stitches ↔ finished size; fabric choice first (with 3 suggestions + reasons).
- Pipeline stages 1–9 (prepare, shrink, palette, map, clean up, faces/eyes, fractionals,
  backstitch, stitchability check).
- Quality report after every run; presets Beginner / Classic / Detailed / Pixel art;
  compare 3 versions side by side; one-tap "Fix confetti".

**Done when**
- The 4 test images (pet, face, cartoon/logo, landscape with sky) produce Classic results
  with under 1% lone stitches and no lost eye highlights.
- Processing a 160 × 128 chart takes under 10 seconds on the owner's server CPU (6-core desktop CPU).
- Quality report numbers are covered by unit tests.

## 0.6b User accounts (added 2026-12-19, owner's request)

ADR 0011. Moved forward from 0.11 ("multi-user progress if wanted").
- Private libraries: each person sees only their own charts, designs and imports.
- The admin adds, disables, resets and removes accounts; one-time invite links.
- "Share with…" gives another person their own copy with their own progress.

**Done when**
- Automatic tests show one person can't see, change, export or delete another
  person's chart, by any route.
- An invite link creates one account and then stops working.
- The owner adds a second person on iPhone or iPad and shares a chart with them.

## 0.7 Create mode: editor and outputs

- Grid editor: pencil, fill, replace colour, select/move, undo/redo, backstitch (incl.
  "join the dots"), French knots, fractionals, protect mask, trace-over image, layers
  (basic), display modes, stitched-look preview with fabric show-through.
- Symbols: StitchHaven Symbols font (~100 glyphs, OFL, built with fontTools) and the
  assignment rules (Addendum §5).
- Outputs: Print PDF, Pattern Keeper PDF (Addendum §6), OXS, PNG, CSV shopping list,
  "Start stitching" (opens in the tracker).
- Editing a design that already has progress keeps progress on unchanged squares and warns
  how many changed squares lose it.

**Done when**
- Generated PDFs: symbols select as text in a PDF reader; StitchHaven's own PDF reader
  reads them back with every stitch correct (round-trip test).
- The owner prints the symbol test sheet at 14 and 18 count and no symbols blur together.
- Pattern Keeper PDF imports into Pattern Keeper on an Android device with no manual fixing
  (owner test).

## 0.8 Progress importers

Addendum §7.
- Common importer: adapter list, per-colour count check, alignment screen, one undoable
  step, history labelled by source and not counted as "today".
- Screenshot import (any app that fills finished stitches with colour).
- Paper chart import: highlighter-marked squares from a photo.
- File adapters, each only once real sample files exist: Pattern Keeper, Markup R-XP,
  Cross Stitch Saga, StitchHub (HUBS/HUBW), Evenweave.

**Done when**
- Each finished adapter imports its sample files with per-colour counts matching the other
  app exactly.
- A sample file from an unknown or newer version fails with a clear message, not a crash.

## 0.9 Engine D: photo/scan chart import (no AI)

November's phase 0.4, unchanged: OpenCV pipeline, perceptual-hash clustering, Tesseract
legend OCR, review tooling.

## 0.10 Local AI

November's phase 0.5, plus Create mode extras: GPU background removal, subject/importance
map, face/eye detection for the protect mask, and the experimental qwen3-vl "review my
preview" suggestions (suggestions only, never changes the chart).

## 0.11 Extras

November's 0.7: watch folder auto-import, MCP endpoint, multi-user progress if wanted,
upstream-sync pass.

## 0.12 Pattern sources (EXPERIMENTAL, added 2026-12-20, owner's request)

Optional add-on, built last: needs 0.9 (Engine D), 0.10 (local AI) and 0.11 (watch
folder). Behind an "Experimental" setting, off by default. A new Browse tab with three
sections; every chart lands in the normal library, ready to track or export.

1. **Vintage: Antique Pattern Library** (antiquepatternlibrary.org). Public domain scans
   of old pattern books (borders, alphabets, monograms, florals, many c. 1900). The server
   keeps a small local index (title, era, theme, thumbnail) and downloads a PDF only when
   picked. Scans go through Engine D and local AI. APL's terms are free distribution,
   not for sale: keep their credit and notice on each imported chart.
2. **Archive: Internet Archive search.** The public search API finds cross stitch,
   sampler and alphabet books. Filter by old publication date and label results
   "likely public domain" (a date is not a guarantee). The user picks pages to import
   through the same scan pipeline.
3. **Free sites: links plus easy import.** DMC, LoveCrafts, Fat Quarter Shop,
   Gathered.how, Sprite Stitch and designer freebies are personal-use only, often behind
   a login. Do not scrape or copy their catalogues. Show a curated links page that opens
   each site's free section, and import what the user downloads via an iPhone Share Sheet
   action and the 0.11 watch folder.

Keep the APL index and the links list as data files that are easy to update, not
hard-coded (sites change).

**First step:** before building the browsing side, test how well 0.9/0.10 read 5 APL PDFs
(faded, printed symbols) and write down the success rate. If they read badly, ship only
section 3.

**Done when**
- Browse tab shows the three sections behind the Experimental setting.
- 5 APL scanned charts import into stitchable charts, with the success rate recorded.
- Share Sheet and the watch folder both drop downloaded PDFs straight into the library.
- Nothing from personal-use sites is scraped, cached or redistributed.
