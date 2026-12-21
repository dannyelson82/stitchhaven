# Decisions log

One line per decision made without the owner: date · decision · why · how to undo.
Full reasoning in the linked ADR.

| Date | Decision | Why | How to undo |
|---|---|---|---|
| 2026-12-19 | Created `dannyelson82/stitchhaven` (public, empty) with `gh repo create` because the README's "Import repository" step hadn't been done; history comes from cloning upstream | The plan needs the repo; public like the other Haven repos (README step 1) | Delete the repo on GitHub (Settings → Danger Zone) |
| 2026-12-19 | Work stays in local stacked branches until pushing works (OWNER-TODO #1) | GitHub refuses the first push: this machine's login lacks the `workflow` permission | Once pushed, nothing to undo |
| 2026-12-19 | Kept upstream's 6 fixture PDFs in the repo (inherited history) | Upstream publishes them; the inherited tests need them; removing them means rewriting history | Ask, then delete `fixtures/*.pdf` in a commit (history keeps them) — see OWNER-TODO |
| 2026-12-19 | GPL-3.0-or-later, MIT notice kept ([ADR 0001](../adr/0001-license-gpl-3.md)) | SPEC.md §1 | New ADR |
| 2026-12-19 | Login model, no LAN bypass, no 2FA ([ADR 0002](../adr/0002-authentication-model.md)) | SPEC.md §7; owner isn't on the server's LAN | New ADR adding a bypass setting |
| 2026-12-19 | Audit log in 0.1 ([ADR 0003](../adr/0003-audit-log-in-foundation.md)) | SECURITY.md needs it from the start | — |
| 2026-12-19 | Quarter slots + half direction layout ([ADR 0004](../adr/0004-chart-storage.md)) | Addendum §2.1 | Migration downgrade to 0006 |
| 2026-12-19 | No setup code on first run ([ADR 0005](../adr/0005-first-run-admin-creation.md)) | Same as ReelHaven | New ADR |
| 2026-12-19 | Env prefix `STITCHHAVEN_`, data in `/config`, port 7373, DB file `stitchhaven.db` | Haven conventions (SPEC.md §4, §9) | Change `app/config.py` and the Dockerfile |
| 2026-12-19 | OpenAPI JSON for signed-in users only, no Swagger page | Swagger loads a CDN script (self-hosting rule, CSP) | Re-add `/api/docs` with self-hosted assets |
| 2026-12-19 | Design tokens in `stitchhaven.css`, no Mantine yet ([ADR 0006](../adr/0006-suite-look-and-gestures.md)) | Keeps upstream merges and the inherited e2e tests working | Rebuild screens in Mantine later; drop the CSS import |
| 2026-12-19 | Inter + Space Grotesk bundled from @fontsource (ADR 0006) | Design fonts with no third-party request | Remove the imports in `stitchhaven.css` |
| 2026-12-19 | Touch: one finger marks (tap or drag), two fingers move; mouse drag still moves (ADR 0006) | Addendum rule 1; a mouse has no second finger | Remove the touch branch in `TrackScreen.onPointerMove` |
| 2026-12-19 | Park/Unpick buttons show a "next version" note until phase 0.4 (ADR 0006) | Design shows 5 tools; features are phase 0.4 | — |
| 2026-12-19 | API sends every time as UTC (`app/schemas.py`) | SQLite drops the zone; browsers outside UTC sorted "recent" wrongly | Remove `_as_utc` in `app/schemas.py` |
| 2026-12-19 | Chart files (OXS, PAT, XSD) skip the PDF wizard; warnings for anything skipped ([ADR 0007](../adr/0007-chart-files-and-parts.md)) | These formats are exact | Remove the `CHART_FILE_PATTERN` branch in `ImportScreen.upload` |
| 2026-12-19 | Non-DMC threads, blends and beads become `U<n>` placeholder threads (ADR 0007) | Never recolour silently; Threads screen comes in 0.5 | Map them in `app/formats/*.py` |
| 2026-12-19 | PAT/XSD readers ported from stitchx (ISC), PCStitch 7 and Pattern Maker 4.8.4.12 only (ADR 0007) | Proven bounded readers with synthetic fixtures | Delete `app/formats/pat.py`, `xsd.py` |
| 2026-12-19 | `.stitchhaven` = zip built on the backup's per-chart dump; import always makes a new chart (ADR 0007) | One writer for both; never overwrites | Delete `app/stitchhaven_file.py` |
| 2026-12-19 | Parts: import each file, then add at a column/row; filled squares never change (ADR 0007) | Keeps progress where it is; overlapping pages are common | Delete `app/chart_parts.py` and the Parts panel |
| 2026-12-19 | Import warnings stay English server text for now (ADR 0007) | They carry counts and names | Turn them into codes + i18n keys |
| 2026-12-19 | Stats by day computed from events, "day ends at" 0:00–6:00 (default 3:00) in the person's time zone ([ADR 0008](../adr/0008-stitching-comfort.md)) | Addendum §2.6; late-evening stitching counts for the evening | Change `app/stats.py` |
| 2026-12-19 | Parking: one mark per colour, tracker polls every 3 s (ADR 0008) | Simplest way to sync "within a few seconds" | Replace polling in `useComfortMarks.ts` |
| 2026-12-19 | Long-press (550 ms) fills the 10×10 block; pen marks, fingers move once a pen is used (ADR 0008) | Roadmap 0.4 gestures | Remove the timer and `penSeenRef` in `TrackScreen.tsx` |
| 2026-12-19 | Work area is per session, not synced (ADR 0008) | A view aid, not chart data | Save it with the chart |
| 2026-12-19 | Rotate/mirror view and free-form lasso not built (ADR 0008) | Kept phase 0.4 moving; rectangle select covers "mark area done" | Build later |
| 2026-12-19 | Added `tzdata` (Python) dependency | Slim images may lack time zone data | Remove from `pyproject.toml` |
| 2026-12-19 | Thread colours from stitchx's DMC/Anchor lists (ISC), stored as Lab D65 ([ADR 0009](../adr/0009-threads-and-colour.md)) | Roadmap 0.5 names stitchx; best available open data | Replace `app/data/threads/*.csv` and rerun the script |
| 2026-12-19 | Calibration is shared by the server, applied when palettes are sent (ADR 0009) | One household, one set of threads; old charts follow without rewriting | Store per person / rewrite palettes |
| 2026-12-19 | Shopping list sums unrounded remaining needs, minus stash, rounded up once (ADR 0009) | Matches "project needs minus stash" without buying extra skeins per chart | Round per chart in `app/shopping.py` |
| 2026-12-19 | Threads screen has a 4th tab, Colours (design had 3) (ADR 0009) | The calibration screen and colour card needed a home | Move it to Settings |
| 2026-12-19 | `.gitignore` re-includes `backend/app/data/` | The `data/` rule (runtime data) also hid the shipped thread lists | Rename the folder |
| 2026-12-19 | Create mode uses only numpy + Pillow, no OpenCV/scikit-* ([ADR 0010](../adr/0010-create-mode-conversion.md)) | Smaller image, pure testable maths; fast enough (1.3 s per 160×128 version) | Swap stages for OpenCV/scikit equivalents in `app/create/` |
| 2026-12-19 | Photos: ICC profile → sRGB (perceptual) → Lab; HEIC not read (ADR 0010) | Threads are inside sRGB; iOS uploads JPEG | Convert to a wide space instead |
| 2026-12-19 | Eye highlights protected by a "small bright spot in a dark area" rule; no face detection yet (ADR 0010) | Done-when needs highlights kept; AI detection is phase 0.10 | Replace `highlight_mask` |
| 2026-12-19 | Colour families, ΔE 8 neighbour rule, skin/fur rules, auto backstitch not built (ADR 0010) | Kept phase 0.6 moving; hand tools come in 0.7 | Build in `app/create/pipeline.py` |
| 2026-12-19 | Detailed preset merges colours under ΔE 3 instead of 5 (ADR 0010) | At 5 it looked the same as Classic on skies | Change `presets.py` |
| 2026-12-19 | User accounts come next, before phase 0.7 (owner's request); private libraries, sharing, admin-added accounts and invite links ([ADR 0011](../adr/0011-user-accounts-and-sharing.md)) | Owner wants other people on the server | Revert the users PR |
| 2026-12-19 | Privacy enforced with one ORM owner filter (`app/ownership.py`) instead of editing every route (ADR 0011) | Inherited routes stay private without rewrites; keeps upstream merges small | Add explicit owner checks per route |
| 2026-12-19 | Sharing a chart gives the other person their own copy (ADR 0011) | Each keeps their own progress with no change to the progress tables | Add a share table and per-person progress |
| 2026-12-19 | Full backup and restore are admin-only (ADR 0011) | They hold everyone's charts | Add a per-person export |
| 2026-12-19 | Thread calibration, recipes and fabrics stay shared by everyone (ADR 0011) | They describe threads and charts, not a person | Add `owner_id` to calibration |
| 2026-12-19 | Unraid template points at `:edge` until the first release (`:latest` doesn't exist yet) | First install failed with "manifest unknown" | Change back to `:latest` at v0.1.0 |
| 2026-12-20 | StitchHaven Symbols font built from DejaVu Sans Bold (Vera licence) instead of drawing 100 OFL glyphs ([ADR 0012](../adr/0012-editor-symbols-and-exports.md)) | Same freedom to embed and share; months less drawing | Redraw glyphs and rebuild with `tools/build_symbol_font.py` |
| 2026-12-20 | Small key on print pages uses a second font name, "StitchHaven Key" (ADR 0012) | PDF readers read glyphs of the chart font as chart squares | Drop the mini key |
| 2026-12-20 | A chart's own symbols win over remembered ones; memory applies to new charts (ADR 0012) | The PDF must show what the app shows | Swap the order in `exports/common.py::choose_symbols` |
| 2026-12-20 | Editor saves the whole chart; "unchanged" = same thread in the same place (ADR 0012) | Reordering or adding threads costs no progress | Compare palette indices instead |
| 2026-12-20 | Protect mask, layers, selection and trace picture are editor-session only (ADR 0012) | No new tables; the picture never leaves the device | Store them per chart |
| 2026-12-20 | "Layers (basic)" = the four stitch kinds, each hideable and lockable (ADR 0012) | Real drawing layers need a new grid model | Add layer columns to the grid |
| 2026-12-20 | 255 symbols instead of 100, so charts can have up to 255 threads (owner's request; [ADR 0013](../adr/0013-255-symbols.md)) | Owner asked; 255 is the chart format's limit | Trim `app/symbols.py` back to tiers 1-3 and rebuild the font |
| 2026-12-20 | PDF key heading repeated on every key page; key rows in Helvetica (ADR 0013) | A long key otherwise isn't read, or is mistaken for the chart | Revert in `exports/chart_pdf.py::key_pages` |
| 2026-12-20 | PDF reader prefers fonts with square grid spacing as the symbol font (ADR 0013) | A long key tiled more pages than the chart | Revert `_pick_symbol_font` in `app/type_a.py` |
| 2026-12-20 | Phase 0.8 starts with screenshot and paper-photo import; app file adapters wait for sample files ([ADR 0014](../adr/0014-progress-import-from-pictures.md)) | Owner has no sample files yet; addendum §7 says adapters only once samples exist | Hide the sources in `app/progress_import/sources.py` |
| 2026-12-20 | Imported progress is one change labelled `import:<source>`, not counted as today, undone by the same squares unmarked (ADR 0014) | Addendum §7: one undoable step, labelled, not "today" | Drop `source` from `ProgressSyncRequest` |
| 2026-12-20 | Activity history leaves out changes that aren't stitching (imports, chart edits) | They were counted as today's stitches in the history chart | Revert the filter in `get_activity` (`app/api/patterns.py`) |
| 2026-12-20 | Engine D reads photos, scans and image-only PDFs into the import wizard without AI ([ADR 0015](../adr/0015-engine-d-photos-and-scans.md)) | SPEC §5.3; every step works by hand, AI later only speeds it up | Stop calling `detect_engine_d` in `app/api/imports.py` |
| 2026-12-20 | OpenCV (headless) added as a backend dependency (ADR 0015) | Page finding, line masks, perspective and resampling | Remove with engine D |
| 2026-12-20 | FlossCross PDF exports get their own reader, matching symbols by glyph id ([ADR 0016](../adr/0016-flosscross-pdf-reader.md)) | The owner's first real chart; the inherited readers don't take it | Remove `detect_flosscross` from `app/api/imports.py` |
| 2026-12-20 | Pattern Keeper `.pk_progress` files import progress square by square ([ADR 0017](../adr/0017-pattern-keeper-progress-files.md)) | The owner sent a real export and screenshots to check it against | Set `pattern-keeper` unavailable in `app/progress_import/sources.py` |
| 2026-12-20 | msgpack added as a backend dependency (ADR 0017) | Pattern Keeper's progress files are MessagePack | Remove with the Pattern Keeper reader |
| 2026-12-20 | One import brings a chart, its Pattern Keeper progress and its thread swaps, read from thread-list screenshots ([ADR 0018](../adr/0018-pattern-keeper-one-step-import.md)) | The owner's rule: always import the swaps | Remove the box from the Palette step |
| 2026-12-20 | RapidOCR (rapidocr + onnxruntime) for reading screenshots, instead of Tesseract (ADR 0018) | Offline, pip only, bundled models; reads the owner's screenshots cleanly | Remove with the Pattern Keeper swap reader |
| 2026-12-20 | Older FlossCross PDFs with picture symbols: match grid and key by a fingerprint of the pictures' pixels ([ADR 0019](../adr/0019-flosscross-picture-symbols.md)) | The owner's Dragon chart; exact like glyph ids | Remove the picture path in `flosscross_pdf.py` |
| 2026-12-20 | PDF charts drawn as coloured squares: a separate reader after all others, matching squares to key swatches by colour ([ADR 0020](../adr/0020-colour-squares-pdf.md)) | The owner's Pumpkin Tower; type B/C's guards protect the reference PDFs | Remove `colour_squares_pdf.py` and its call in `imports.py` |
| 2026-12-20 | Table-key charts read by the general symbol-key reader as a second opinion when type A leaves symbols unrecognised; blends carried through the import ([ADR 0021](../adr/0021-table-key-charts-and-blends.md)) | The owner's Kraken; taken only when every square matches | Remove the second-opinion call in `imports.py` |
| 2026-12-20 | Photo and scan keys are read with RapidOCR (already bundled) instead of Tesseract, and paired with symbol groups only when clearly better than any other choice ([ADR 0022](../adr/0022-reading-the-key-in-photos.md)) | No extra system package, offline, better on photos; never a wrong thread | Remove the `_apply_key` call in `engine_d/detect.py` |
| 2026-12-20 | The app starts in English on every device instead of following the device's language; French stays available in Settings → Language | The owner's request: always English, keep French | Restore the `navigator.language` check in `frontend/src/i18n/index.tsx` |
| 2026-12-20 | Photo imports keep the straightened picture with the job; a symbol gallery on the Palette step shows sample squares per row and merges or splits rows ([ADR 0023](../adr/0023-symbol-gallery-for-photo-imports.md)) | SPEC §5.3 step 8; mistakes in grouping were invisible | Remove the gallery card, router and `save_result` call |
| 2026-12-21 | Several photos of one chart are joined by matching their own squares where they overlap; the best view of each square wins; photos that join nothing are placed by the user | [ADR 0024](../adr/0024-one-chart-from-several-photos.md) |
| 2026-12-21 | Create mode finds faces with the small YuNet model on the CPU (fetched at build time, never in git), brought forward from phase 0.10; optional backstitch outlines from ink lines; dropped colours re-map per stitch, with no immune colours; lone stitches kept on purpose are reported apart ([ADR 0025](../adr/0025-create-faces-outlines-and-colour-merging.md)) | The owner's 7 test pictures: drifting colours, lost eyes and outlines | Remove the `detect_faces` and `with_outlines` calls in `api/create.py` |
