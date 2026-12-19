# StitchHaven spec addendum (19 Dec 2026)

Decisions made after the November `SPEC.md`. Where they conflict, this file wins.
Phases are in `ROADMAP.md`. The research behind these decisions is in
`docs/research/2026-12-app-research.md`.

---

## 1. Look, layout and workflow (approved design)

Design canvas (approved by the owner):
https://claude.ai/artifact/4S4te8fFBWR9icb385w7UY
Screens: Overview, iPhone Home, iPhone Stitching (prototype), iPhone Import check,
iPhone Threads, iPhone Stats, iPad Stitching, iPad Create mode "Pick a version"
(prototype). Export screenshots from the canvas into `docs/design/` for reference.

**Sections (main bar):** Stitch · Create · Threads · Stats. Settings from the avatar/menu.

**Two workflows**
- Have a chart: Add (PDF, photo, OXS, several files ok) → Check & fix (size, overlap,
  key) → Stitch → Finish.
- Make one: Image → Size & fabric → Pick a version (compare 3) → Touch up → Stitch or
  Export (Pattern Keeper PDF, Print PDF, OXS).

**Design rules (each fixes a real complaint, see research)**
1. One finger marks, two fingers pan/zoom, always. No mode switch for moving. Lock button
   makes the chart read-only. Undo always on screen.
2. Highlight = dim everything else + outline the chosen stitches (amber ring). Never rely
   on tinting; must work for DMC 310 on the dark theme.
3. Marked stitches fill with thread colour by default; symbols stay visible (toggle).
4. Key always on screen: bottom strip on iPhone, sidebar on iPad (symbol, DMC number,
   stitches left, strands).
5. Sync is automatic and invisible. Every mark is saved immediately. Stats kept forever.
   "Day ends at" setting.
6. Simple by default: tracker shows Mark, Park, Unpick, Highlight, More. Everything else
   lives under More. 3-card first-open walkthrough, "How it works" page, (?) on every screen.
7. Import is a guided check: confirm stitch count and page overlap, map symbols from the
   key page (not from chart symbols), list missing colours before stitching.
8. Support every method: cross-country (highlight + auto-jump), parking (corner + jump
   list), 10×10 blocks (long-press fill), diagonal guides.
9. Continue card + last-stitch marker.
10. Screen stays awake while stitching. Evening dark theme for the chart + Daylight theme.
11. Threads hub: stash, one shopping list across all projects, skein estimates.
12. Create mode: wizard with live preview, colour limit before conversion, compare 2–3
    versions, quality report, one-tap Fix confetti, starter palette, trace-over image.
13. Data lives on the server (plus BackupHaven); never browser-only storage.

**Visual tokens used in the design:** ground #F7F6F3, ink #1C2024, muted #5B6168,
accent #0F766E (dark theme accent #2BB3A6), highlight ring #F5B63C, dark chart background
#111418, cards #FFFFFF with #E4E1DA borders. Fonts: Space Grotesk (headings), Inter (text).
Match PlanHaven/ReelHaven's Mantine setup and map these tokens into the Mantine theme.
Touch targets at least 44 px.

---

## 2. Chart storage

Keep CrossStitchHelper's model (patterns, palette_entries, grids, progress,
progress_events, recipes, import_jobs; progress stored separately from the grid;
versioned events for undo and sync; IndexedDB offline queue). Add:

1. **Fractional stitches with direction.** Today half/quarter is one colour per cell with
   no direction or corner. Add per cell: 4 quarter slots (TL, TR, BL, BR), each with its own
   palette index, plus half-stitch direction (/ or \). A 3/4 = half + quarter in the same
   colour. Petite stitches use the quarter slots. Progress: one bit per slot.
2. **Blends.** A palette entry can hold 2 threads (brand, code, strands each).
3. **Thread catalogue** (shared): code, name, Lab master value (D65), derived Display P3
   and sRGB, calibrated Lab, checked date, notes. Palette entries reference it. Brand
   conversion tables from stitchx.
4. **Fabric per chart:** type (Aida/evenweave/linen), count, over-2, colour (Lab), name.
5. **parking_marks:** thread, cell, corner, created. **unpick_flags:** cell or element,
   note.
6. **Progress details:** last-stitch marker (row, col, time). Every event gets `device`,
   `source` (user / import:<app>), `counts_for_today`. Daily stats are computed from events
   using the user's "day ends at" time (never stored as lost-able daily totals).
   **sessions** table (start, end, stitch count).
7. **chart_sources:** file, SHA-256, part number, grid area it fills, added date (multi-PDF
   charts and stitch-along parts).
8. **designs** (Create mode): original image, crop, background mask, protect mask, size,
   fabric, preset, all settings, quality report. **design_versions:** each saved edit.
   "Start stitching" turns a design into a chart. Editing a design with progress: unchanged
   squares keep progress; changed squares lose it, with a warning giving the count.
9. **User-level:** stash (thread, skeins), symbol memory (thread → symbol), settings (day
   ends at, theme, waste %).
10. **Limits:** 500 × 500 stitches to start. Server keeps 2 bytes per cell; the browser's
    1 byte per cell (max 255 colours) is fine for now.

**`.stitchhaven` file:** zip with `manifest.json` (format version, app version, chart,
palette, fabric), grid layers as binary, backstitch/knots JSON, progress + events, optional
design (original image, masks, settings) and source PDFs. Manifest version means old
files keep opening.

All changes as Alembic migrations on top of CrossStitchHelper's chain, each tested.

---

## 3. Colour (built around the iPhone display)

Why: iPhones since the iPhone 7 have factory-calibrated Display P3 screens that
independent testers measure as extremely accurate with True Tone off. The iPhone is the
reference screen: mismatches with real thread are fixed in the data.

1. Store every DMC colour as CIELAB (D65). Starting values: stitchx DMC list (record source
   and version). Optional later: measure a real DMC card with a colorimeter.
2. Calibration screen ("match to my card"): one swatch full screen, nudge lighter/darker,
   warmer/cooler, more/less vivid until it matches the real thread in daylight. Save the
   correction in Lab with date and who checked. Progress view of checked/unchecked colours.
   Full colour-card grid view.
3. Viewing tips shown in the app (can't be detected): True Tone off, Night Shift off,
   brightness 60–80%, daylight or 5000–6500 K light.
4. Drawing: CSS `color(display-p3 …)` and 2D canvas `getContext('2d', { colorSpace:
   'display-p3' })` on Safari; sRGB fallback. Prefer 2D canvas for colour-critical drawing
   (Safari has had WebGL wide-colour bugs; test before relying on WebGL).
5. Photo import: read the embedded ICC profile (iPhone photos are Display P3), convert to
   Lab with proper colour management (littleCMS via Pillow ImageCms). Untagged = sRGB.
   Never treat P3 as sRGB.
6. Matching: Delta E 2000, with calibrated corrections applied.
7. PDFs embed a colour profile; printed colour is only a guide.
8. Documentation: `COLOUR.md`, an ADR, calibration data as a readable file (one row per
   colour: number, name, original Lab, corrected Lab, checked date, notes), changelog entry
   whenever calibration changes.

---

## 4. Create mode

### 4.1 Pipeline (all colour maths in Lab, Delta E 2000; every number is a default)
1. **Prepare:** crop to subject; lift contrast and saturation slightly; edge-preserving
   smoothing (bilateral or mean-shift); optional background removal and face/eye detection
   for the protect mask.
2. **Shrink:** area-average in Lab to stitch size (after smoothing).
3. **Palette:** k-means in Lab, weighted by importance (protected areas count more); always
   keep darkest dark and lightest light; build colour families (3–5 shades per main colour);
   snap to DMC; merge colours closer than ΔE 5; merge colours used fewer than ~30 times
   (unless protected); neighbouring areas must differ by ≥ ΔE 8 or merge; fabric can be the
   lightest colour.
4. **Map:** no error-diffusion dithering; optional neat two-colour patterns or blends only
   in areas the user marks.
5. **Clean up:** 3×3 majority filter, 2–3 passes (skip protected); merge patches under 4
   stitches into the neighbour with the longest shared border (closest colour breaks ties);
   fill one-stitch holes; remove one-stitch bumps and notches; keep 1-stitch-wide runs of ≥3
   (lines: whiskers, hair).
6. **Faces/eyes/pets:** every eye gets a highlight and a clean dark pupil, both eyes checked
   for matching size; skin 3–5 tones from one family, no grey/green specks; fur follows
   direction.
7. **Fractionals (off by default):** 3/4 stitches only on outer edges of curves/diagonals.
8. **Backstitch (optional):** outer shape + key features only; line colour = darker shade
   of the area (310 only for cartoon styles). Auto is a rough first pass; hand tools are the
   main tool.
9. **Stitchability check:** flag rows with many short colour runs and colours scattered in
   tiny spots.

### 4.2 Quality report (after every run)
Colour count, lone stitches (target under 1%), average patch size, colours under 30
stitches, thread-change score, skeins (+waste %), simple overall grade.

### 4.3 Presets
- Classic designer (default): ~25 colours, full clean-up, no dithering.
- Beginner: ≤12 colours, min patch 8, no fractionals or backstitch.
- Detailed/photo: up to 50 colours, lighter clean-up, gradient patterns allowed.
- Pixel art: exact pixels, no smoothing or clean-up, snapped to DMC.

### 4.4 Fabric
- Fabric list (common Aida/evenweave colours) stored as Lab, calibrated on the same screen;
  custom fabric; optional mottled preview for hand-dyed.
- Chosen in the size step, before colour matching. Auto-suggest 3 fabrics with a reason.
- Areas within ΔE 5 of the fabric stay unstitched.
- Contrast check: threads under ~ΔE 10 from the fabric are flagged (especially outlines).
- Show-through in the stitched preview depends on count and strands; suggest 3 strands for
  light threads on dark fabric. Warn that dark fabric is harder to stitch on.
- Cover page/key list fabric, count, strands; unstitched = "Fabric (unstitched)".

### 4.5 AI (optional, local only)
No open model is trained to make cross-stitch charts. Core conversion stays rule-based.
AI only for: background removal, subject/importance map, face/eye detection, and an
experimental qwen3-vl review of the stitched preview (suggestions only). Pixelization
(WuZongWei6, SIGGRAPH Asia 2022) is research-use-only: never ship it in the repo.

### 4.6 Tools
OpenCV, scikit-image, scikit-learn, numpy, colour-science, Pillow ImageCms, fontTools,
a PDF library that embeds TrueType fonts with a full character map.

---

## 5. Symbols

- Own font "StitchHaven Symbols", ~100 glyphs drawn as SVG, built with fontTools, SIL OFL.
  Shapes may start from OFL/free fonts (Noto Sans Symbols 2, DejaVu). No proprietary
  cross-stitch fonts. `tools/make_symbol_chart.py` in this pack is a working prototype of
  the set, the assignment and a printable test sheet (uses DejaVu Sans Bold as a stand-in).
- Tiers: 1 bold plain shapes + outlines; 2 partial/patterned shapes and signs; 3 letters and
  digits (only non-confusable ones).
- Never: ×; rotation/mirror-only pairs (◄ ►, b d p q, 6 9); O/0; l/1/I; very thin glyphs.
- Assignment: most-used colours get the lightest, simplest symbols; small detail colours
  get bold ones; colours closer than ΔE 15 never share a shape family; optional value mode;
  user override with clash warning; optional "remember my symbols".
- Special stitches: fabric = blank; 3/4 = smaller symbol in the stitched half + diagonal;
  1/4 = small corner symbol; blends = own symbol; backstitch = line styles (solid, dashed,
  dotted, dash-dot) as well as colour; French knots = dots by size/ring style.
- Drawing: symbol ~70% of the square; black or white automatically on colour; key repeated
  small on each page.
- Tests: printable test sheet at 11/14/18 count; PDF round-trip through StitchHaven's reader.

---

## 6. Exports

**Pattern Keeper PDF** (also works for Markup R-XP and other PDF trackers)
- Symbols as real text in an embedded TrueType font (character map intact). Check: symbols
  select as text in a PDF reader.
- Letter or A4 portrait; under 100 stitches per page, default ~60.
- No preview/thumbnail page with a grid (Pattern Keeper reads it as chart).
- Key: one row per thread, no line breaks, same header names as WinStitch/MacStitch's
  Pattern Keeper export (owner will supply a sample; copy them exactly).
- Chart pages carry full stitches only; backstitch, fractionals and knots on separate,
  labelled printable pages.

**Print PDF:** all stitch types, cover page (preview, size, fabric, needle), page-layout
overview, 2–3 overlapping rows/columns between pages, bold line every 10, numbers on the
edges, centre arrows, key with symbol, DMC number, name, strands, stitch count, skeins.

**OXS:** full, fractional (slots), backstitch, knots, palette; read and write share code
with the importer (stitchx). Opened by Cross Stitch Saga, StitchHub, MyCozyApp,
WinStitch/MacStitch.

**Also:** `.stitchhaven` (§2), PNG chart/preview, CSV thread/shopping list.
**Not planned:** writing XSD, PAT, SAGA, .chart (closed formats).

---

## 7. Importing progress from other apps

One importer with an adapter per app; each adapter outputs a list of (row, col, stitch type,
state done/parked/unpick) plus daily history if present.
- Checks: per-colour stitched counts must match the other app; if not, an alignment screen
  (shift rows/columns, page-join off-by-one is the usual cause). One undoable step. Events
  labelled `import:<app>`, not counted as today.
- Universal: screenshot import (filled squares = done), paper-chart photo with highlighter
  marks, paint-in (drag, Fill 10×10, lasso).
- File adapters, in order, each only once real samples exist (owner supplies them in the
  test folders `progress-samples` and `pk-exports`, see `LOCAL_NOTES.md`):
  Pattern Keeper (export-progress file, undocumented), Markup R-XP (zip, undocumented),
  Cross Stitch Saga (progress to iCloud/Files, undocumented), StitchHub (HUBS progress,
  HUBW PDF+calibration+progress, backups), Evenweave (one-file backup).
- Only read files the user exported from their own apps. Never break encryption or copy
  protection (some Saga charts are designer-encrypted: use screenshots/paint-in).
- Adapters check the file version and fail politely; one sample per app kept in tests
  (outside the repo if copyrighted; commit only derived expectations).

---

## 8. Answers to November's open questions

- Thread stash: **yes**, in Threads (§1, §2).
- Print mode: **yes**, the Print PDF (§6).
- Separate progress per person: not decided; keep `owner_id` nullable as CrossStitchHelper
  does, so it stays possible. Ask the owner before building it.

---

## 9. Test assets the owner provides

- DMC colour card with real thread samples (calibration).
- 5–10 designer charts (quality reference; stay outside the repo).
- Test photos: pet, face, cartoon/logo, landscape with sky.
- An Android device with Pattern Keeper (export tests).
- Sample progress files from Pattern Keeper, Markup R-XP, Saga, StitchHub, Evenweave.
- A WinStitch/MacStitch Pattern Keeper PDF export (for exact key header names).
