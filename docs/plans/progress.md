# StitchHaven progress

Resume here: read `~/stitchhaven-pack/AUTONOMOUS.md`, then this file, then `git status`.

## Current state (2026-12-19, overnight autonomous run)

- **Current state (22 Dec):** phases 0.1–0.11 built and merged (PRs up to #38); see "Phase 0.11 done" below. The notes below this list are from the 19 Dec start.
- **Repo:** `/vibe-code/stitchhaven`. Remotes: `upstream` = CrossStitchHelper,
  `origin` = github.com/dannyelson82/stitchhaven (created empty 19 Dec; nothing pushed yet).
- **Push blocker:** the GitHub login on this machine lacks the `workflow` scope, and the
  upstream history contains `.github/workflows/*`, so GitHub refuses the first push.
  Owner fix is OWNER-TODO #1. Until then, all work stays local, in **stacked** branches
  (`phase-0.2` starts from `phase-0.1`, and so on), checked locally with the same commands
  CI runs. Once pushing works: push `main`, then each phase branch, open PRs in order.
- **Test folders:** `/vibe-code/stitchhaven-testcharts/` (outside the repo; empty).


## Every DMC code in every reader (branch `dmc-full`, 22 Dec 2026)
ADR 0037. `app/dmc_codes.py` is the one DMC lookup: 525 stranded colours in their usual
spellings plus the specialty lines. Type A and OXS (33 colours before), types B/C and
E, Pattern Maker and PCStitch (228 before), photos, FlossCross, colour squares and
Pattern Keeper all use it. The free type A chart now uses seven threads the old table
lacked plus Light Effects E321. Guide: docs/guide/chart-files.md.

## Free test charts (branch `fixtures-free`, 22 Dec 2026)
ADR 0036, OWNER-TODO 6 done. The six inherited copyrighted PDFs left `fixtures/`
(copies in the test folder under `upstream-fixtures/`). `app/fixtures_free/` draws four
CC0 charts (`fixtures/free/`: type A, type C overlay, type C framed, type E) that each
reader gets exactly right (`tests/test_free_fixtures.py`). Inherited tests that need the
real files are marked `@upstream_fixtures.needed` (skipped in CI); e2e uses the free
charts. Next: shared progress on one chart (owner said yes, OWNER-TODO 13); internet
access and OAuth at the end (OWNER-TODO 14).

## Phase 0.11 done (22 Dec 2026)
- Watch folder (PR #36), personal API keys (PR #37) and the MCP endpoint (PR #38) merged.
- Upstream sync pass: CrossStitchHelper has no new commits since the fork point
  (recorded in docs/upstream-sync.md).
- "Multi-user progress if wanted": not built; waiting on the owner's decision
  (OWNER-TODO 13).
- Every roadmap phase 0.1–0.11 is now built. What's left is the owner's device checks
  and decisions (OWNER-TODO), draft PR #33 (speed, waits for the owner's test) and the
  open PRs #7, #8 (dependency updates) and #11 (phase 0.12 idea).

## Phase 0.11 part 2b: MCP endpoint (branch `phase-0.11-mcp`)
ADR 0035. `POST /mcp` (`app/api/mcp.py`): JSON-RPC, `initialize` / `ping` /
`tools/list` / `tools/call`, signed in with your own API key. 16 `stitchhaven_` tools
(`app/mcp/tools.py`): reading (charts, progress, stats, import status, picture of a
chart or part, exact squares, threads), Create from a picture (same functions as the
Create screen) and the editor (`edit_chart` runs operations from `app/mcp/edits.py`,
saved through the editor's save; stops before clearing marked stitches unless allowed).
Tried on a running server: picture → 3 versions → chart → backstitch and knots saved.
Guide: docs/guide/agents.md. Tests: `test_mcp_edits.py` (11), `test_mcp.py` (8).

## Phase 0.11 part 2a: personal API keys (branch `phase-0.11-keys`)
ADR 0034. Security fix before the MCP endpoint: the single server-wide API key acted as
the first admin and any signed-in person could create it. Now `api_keys` (migration
0010) holds one key per person; a key acts as its owner only, stops with a disabled
account, and is accepted as `Authorization: Bearer` too. The old key moves to the first
admin. Web: Settings → **API key for AI agents** (`ShApiKeyPanel.tsx`). Guide:
docs/guide/agents.md. Tests: `test_auth.py` (3 new), `test_migrations_stitch.py`,
e2e `sh-api-key.spec.ts`.

## Phase 0.11 part 1: watch folder (branch `phase-0.11-watch`)
ADR 0033. `app/watch_folder.py` (looks in `/charts` at startup and every 5 minutes;
each file once, by SHA-256; new files wait 60 s), `app/models_watch.py` + migration
0009, `app/api/watch_folder.py` (state, **Look now** for admins, **Remove**). Import jobs
are made by `register_job`, shared with uploads. Web: **From your watch folder** on the
Import screen (`ShWatchFolder.tsx`). Guide: docs/guide/watch-folder.md. Tests:
`tests/test_watch_folder.py` (8). Checked in the app: a drawn chart and a fixture PDF
dropped in, **Look now** found and read both, **Check and import** opened the wizard
with grid and key filled in.

## Phase 0.10 part 3b: doubtful squares and DINOv2 measured (branch `phase-0.10-doubtful`)
ADR 0032. On drawn charts (6 charts, 12,000 squares) scans and phone photos give 0
wrong squares, so neither an AI judge nor DINOv2 has anything to fix. Heavily blurred
pictures fail at the grid instead; a faint-line second try was tested and dropped.
Waiting for the owner's real chart photos (OWNER-TODO 7) before building either.
**Phase 0.10 done** apart from that.

## Phase 0.10 part 3a: AI key reading measured (branch `phase-0.10-ocr`)
ADR 0031. `glm-ocr` against the bundled reader on the owner's 15 designer key pages
(367 numbers) as scans, photos and hard photos: the bundled reader wins (90 % vs 85 %
on hard photos), so AI key reading isn't added. Fixed: fabric counts on the key page
("14 ct", "16 Count", "Aida 14") were read as DMC 14/16/18; now 0 wrong numbers.
Test: `test_fabric_counts_on_the_key_page_are_not_threads`.

(Doubtful squares and DINOv2: measured in part 3b, ADR 0032.)

## Create: details kept, shape kept, full-screen view (branch `create-fullscreen`, owner request)
ADR 0030. The tidy-up only changes a stitch to a close shade (`Preset.detail_delta_e`),
so outlines, pupils, glasses and badge letters survive; letters the fabric's colour
are protected too; with **Keep the picture's shape**, a picture taller than 500
stitches gets a narrower chart (the owner's poster: 375 × 500, was squashed to
450 × 500). **View full screen** under the versions (`ShVersionViewer.tsx`): zoom,
drag, arrow keys, **Use this version**. Tests: `test_create_shape.py`, new cases in
`test_create_pipeline.py` and `test_create_text.py`, e2e `sh-create-fullscreen.spec.ts`.

## Create: readable lettering and faster versions (branch `create-text`, owner request)
ADR 0029. `app/create/text.py` (lettering), `app/create/versions.py` (versions side by
side), faster colour matching and patch merging. Report notes **Lettering kept sharp**
and **Some lettering is too small to read clearly**. The owner's poster at 450 × 500,
100 colours: about 8 minutes → 49 s; "WHO YOU GONNA CALL?" and the building labels now
read. Tests: `tests/test_create_text.py`, `tests/test_create_speed.py`.

## Every fabric type and count (branch `create-25ct`, owner request)
ADR 0028. `app/create/fabric_kinds.py`, `GET /create/fabric-kinds`; Create's
**Fabric type**, **Count** and **Over 1 thread / Over 2 threads**; 18 more fabric
colours; the kind on the chart and in exports. Tests: `tests/test_fabric_kinds.py`,
`e2e/sh-create-fabric-kinds.spec.ts`. Not done: fabric type and "over two" for imported
charts.

## Phase 0.10 part 2: subject finder and background removal (branch `phase-0.10-subject`)
ADR 0027. `app/create/subject.py` (U²-Net on the CPU, fetched with a checksum in the
Dockerfile and CI), Create route `/create/designs/{id}/subject`. Web: **Crop to the
subject** shortcut; **Leave the background unstitched** now uses the subject (old
plain-border rule as fallback). Tests: `tests/test_create_subject.py`.
On the owner's 7 pictures the background is removed cleanly from the squirrel's garden,
the portraits and the swans; cropping the swans to their box fills the chart with them.

Still to do in 0.10: doubtful squares in imports; DINOv2 symbol embeddings (AI key
reading measured and not adopted, ADR 0031).

## Phase 0.10 part 1: local AI connection and "Review my preview" (branch `phase-0.10-ai`)
ADR 0026. `app/ai/` (client for Ollama or OpenAI-compatible servers, local network only
unless allowed; server-wide settings; answer cache; versioned prompts with schemas),
`app/api/ai.py` (status, settings, check, download, test on a sample), Create route
`…/versions/{id}/review`. Web: **Settings → AI (optional)** for admins, **Ask AI for
suggestions** in Create. Guide: docs/guide/ai.md (tested models and licences). Tests:
`tests/test_ai.py` (recorded answer, no live model), `e2e/sh-ai.spec.ts`.
Live check on the owner's cartoon: 4.4 s, five suggestions about real losses (whiskers,
steam, lettering). The plain `qwen3-vl:4b` (thinking edition) is unusable here: 23–170 s
and often no answer.

(Part 2, the subject finder, followed in ADR 0027.)

## Create mode polish (branch `create-polish`; owner's 7 test pictures, 21 Dec)
ADR 0025. The owner sent seven pictures (in the test folder, `photos/`) asking for Create
to be finished and polished. Changes: colour merging re-maps each dropped colour's
stitches to their own nearest colour (no drift; no immune colours); close small patches
join their surroundings (ΔE 8 rule); faces found with YuNet on the CPU
(`app/create/faces.py`; model fetched at build, never in git) get extra weight,
protected features and matched pupils; optional **Add outlines (backstitch)**
(`app/create/backstitch.py`); lone stitches kept on purpose are reported apart. Tests:
`tests/test_create_polish.py`, `tests/test_create_api.py`,
`e2e/sh-create-outlines.spec.ts`. Owner's follow-up the same day: the size step now
takes **Stitches across** and **Stitches down** (with **Keep the picture's shape** off,
the picture is trimmed to fit, never stretched; `image.fit`) and **Choose the number of
colours** (every version up to that many; `max_colours`).

Classic, owner's pictures (lone % counting kept spots, faces found):
| Picture | Size | Colours | Lone % | Faces |
|---|---|---|---|---|
| Cartoon squirrel | 140 × 105 | 25 | 0.19 | 0 |
| Painting, man with lights | 150 × 100 | 25 | 0.47 | 1 |
| Painting, man and dog | 150 × 150 | 25 | 1.17 (all kept spots: snow, lights) | 1 |
| Portrait with holiday hat | 110 × 134 | 25 | 0.21 | 1 |
| Portrait | 110 × 110 | 24 | 0.17 | 1 |
| Swans in snow | 110 × 147 | 10 | 0 | 0 |
| Poster | 150 × 200 | 25 | 0.77 | 9 |

So the phase 0.6 Done-when check on real photos now passes (6 of 7 under 1 %, the
seventh only kept spots). Weak spot: the faded swans photo loses the swans' shape (a
subject finder, phase 0.10). Still not done: colour and skin families, fur direction,
fractionals, blends.

## Phase 0.9: one chart from several photos (branch `photo-multipage`)
ADR 0024, owner request of 20 Dec 2026. Each photo is straightened on its own; all
squares are grouped together; `app/engine_d/join.py` places photos by their
overlapping squares (refusing unclear joins), and merges them with the best view of
each square winning. `app/engine_d/parts.py` reads the photos and builds the joined
picture, which the key, symbol pictures and gallery use unchanged.
`app/api/photo_parts.py`: add photos, see the layout, move a photo. Screen: **Is the
chart in more than one photo?** on the Palette step, with a map of the photos. Tests:
`tests/test_engine_d_join.py` (offsets, noisy overlaps, repeating patterns, four
photos in any order, best view, unsure), `tests/test_engine_d_parts.py` (four photos
at different angles for symbol and colour charts with every square right, a steep
photo, pages that don't overlap, a photo with no grid, and the API including moving a
photo), and the browser test `e2e/sh-phase09-photo-parts.spec.ts`. Not done yet:
placing non-overlapping pages by their ruler numbers; testing with the owner's own
photo sets (OWNER-TODO 7).

## Phase 0.1 — Fork, foundation and chart storage (branch `phase-0.1`)

Done (commits on `phase-0.1`):
- Pack copied in (server names replaced by generic wording); LOCAL_NOTES.md gitignored.
- GPL-3.0-or-later + NOTICE + MIT notice kept (ADR 0001).
- Image: `/config`, port 7373, `STITCHHAVEN_` settings, UMASK, no uvicorn access log.
- Login (ADR 0002, 0005): setup, sign in/out, sessions, CSRF, throttle, API key,
  security headers, signed-in-only OpenAPI. Audit log (ADR 0003).
- Chart storage (ADR 0004, migration 0007): slots + half direction, blends, catalogue,
  fabric, parking, unpick, event device/source, last stitch, stitch sessions, chart
  sources, designs + versions, stash, symbol memory, user settings. Backups carry them.
- Web: setup/sign-in screens, Account panel, CSRF in `apiFetch`, slots in Dexie cache.
- CI: port 7373, e2e signs in (global setup), `edge.yml`, `privacy.yml`.
- Unraid template, icon (`tools/make_icon.py`).
- Docs: README, CLAUDE.md, ARCHITECTURE.md, SECURITY.md, docs/guide/, upstream-sync.md,
  OWNER-TODO.md, decisions-log.md.

Checks:
- Baseline before changes: 225 backend tests passed.
- New backend tests (auth, migrations up/down, 3/4 + 1/4 slots, backup round trip) pass;
  ruff + mypy clean; frontend typecheck + build pass.
- In progress: full backend suite, local e2e run, local image build (buildx `tower`).

## Picture-symbol charts with short pages (branch `flosscross-short-pages`)
The owner's test run of 13 PDFs: 8 read, 5 didn't. Two of the five were older FlossCross
charts (a picture per square), and they now read exactly, every thread's count equal
to the key's: Black & White Pattern-1 (180 × 180, 6 threads) and Northern Light in
Winter Forest (200 × 200, 44 threads). The cause: a page's grid was measured from its
stitches, so on pages where the stitches start inside the grid the ruler numbers were
ignored. Pages of the last rows, with under 100 stitches, were dropped too. Now the
drawn grid is used when it holds every stitch, and such a page needs only 10. The
"Design size: 200 x 200 stitches" line is read as the chart's size. All the other
uploaded charts give the same squares as before.
Vintage Red Truck (Cross Stitch Pro Platinum) now reads too: 60 × 60, 28 threads,
2837 stitches, as its first page states. Each square has a filled colour shape behind
its symbol, whose edges were taken for grid lines (filled shapes are now skipped), and
one symbol ("#") is in a second font (a font counts as a second symbol font when it is
in the key and on the chart, with no spaces and not only digits).
Santa Claus is Coming to Town (Adobe InDesign, chart and key on one page) reads too:
124 × 184, 22 threads. Its key ("DMC | Anchor | Stitch Count", no "Symbol" heading)
shows each symbol as a small picture on its colour; those are paired with the chart's
symbols by look (ink = what stands out from the square's colour) and by colour, and a
single leftover pair goes together. 19 threads match the key's counts exactly; three
differ by 1-5 stitches from what the chart draws (the key's own counts are off).
Extraordinary Birds (MacStitch) reads too: 181 × 225 as stated, 34 threads, every
chart symbol matched. MacStitch writes symbols in two fonts with spaces between them
("c c I c"), heads its key "Number | Name" (no "Symbol"), runs the key onto a page
without headings, and counts a blank margin in its stated size (the crop now moves
only as far as the stitches need). Drawn in their thread colours, Birds, Santa and
the truck look exactly like the designs. All 13 uploaded PDFs now read; every chart
read before gives the same squares as before.
## Phase 0.9 (part 2a): reading the key in photos (branch `phase-0.9b`, from `main`)
ADR 0022. `app/engine_d/legend.py` reads the key beside or below the grid with RapidOCR
and pairs each key row with a symbol group (shape) or colour group (colour). It fills
in the code, name and colour, and never guesses when unsure. Tests:
`tests/test_engine_d_legend.py` (8 chart cases flat and photographed, no key, box
removal, solid shapes), and `tests/test_engine_d.py` now checks every group's number.
Fixed on the same branch: on colour charts with symbols, the strokes made a false
spacing a third of the square's, and the grid came out 63 × 33. When one axis's spacing
is a whole multiple of the other's, the bigger one is now taken (`grid.py`).
Known limit, not fixed: on flat colour-block charts (`style="blocks"`), large dark
areas hide the grid lines, and `find_grid` can lose a row or 15 columns. For example,
`make_chart(36, 44, 10, seed=1)` gives 29 columns. The photographed versions read
fine.
Same branch: the key on another page. A scanned PDF's later pages are searched, and
the Palette step has **Is the chart's key in another photo?**
(`app/api/photo_key.py`, `ShPhotoKeyImport.tsx`). The browser check passes.
Next branch (`phase-0.9c`): the symbol gallery, ADR 0023. **Check the symbol groups**
on the Palette step shows each row's sample squares and merges or splits rows
(`app/engine_d/gallery.py`, `app/api/photo_groups.py`, `ShPhotoGroups.tsx`). A merged
pair splits back with at most 2% of squares on the wrong side, on symbol, colour and
colour-block test charts. The browser check passes.
Still to do in 0.9: multi-page photo charts, and the grid limit above.

## Table-key charts and blends (branch `kraken-key`, after `flosscross-pictures`)
ADR 0021. The owner's Kraken (PCStitch, re-saved by text recognition, 350 × 350 on 35
overlapping pages, 53 threads with 13 blends) now reads with every square matched and
every thread's count equal to Pattern Keeper's. Blends go through the import to the
saved chart. In the browser the one-step Pattern Keeper import with its progress file
and photos finds no swaps, which is right. The reference PDFs are unaffected.
Same branch: Rudolph (several key tables, colour swatches behind symbols, a narrow end
strip) matches its Usage Summary; Winter Cabin (centre-counted rulers, side-by-side
"No. color" key, symbols drawn as shapes) matches its stated 2,837 stitches.

## PDF charts drawn as coloured squares (same branch)
ADR 0020. The owner's Pumpkin Tower (one page, 43 × 36, 11 threads, symbol pictures on
coloured squares, key swatches in one picture) now reads with every thread's count
equal to its squares on the page. Tried after every other PDF reader. Tests: made-up
chart with margin, rulers, a stated size one row short, a picture key with a white
swatch and a backstitch key; real file with `STITCHHAVEN_TESTCHARTS`.

## Older FlossCross charts with picture symbols (branch `flosscross-pictures`)
ADR 0019. The owner's Dragon (200 × 200, 116 threads, 13 grid pages, symbols drawn as
pictures) now reads with every square matched and every count equal to the key; type E
had the size only. "BLANK" in a key is DMC white. Tests: made-up picture chart over two
pages, real file with `STITCHHAVEN_TESTCHARTS`.
## Pattern Keeper thread lists: phone photos and blends (branch `pk-photos`)
The owner's Kraken: five phone photos of the thread list. Fixes: photos are turned
upright from their orientation tag; a symbol read into the number ("Z3752") is dropped
by taking the longest real thread number at the end; rows with the same number (blends
are listed under their first thread) are all kept and matched by number and count. All
53 rows read, counts add up to 350 × 350.

## Pattern Keeper one-step import with thread swaps (branch `pk-import`, after `pk-progress`)
ADR 0018. The owner's rule: always import Pattern Keeper's thread swaps. The import's
Palette step asks for the progress file and thread-list screenshots; RapidOCR (offline)
reads them, `pk_threads.match_threads` pairs threads by stitches left, swaps go into
the palette (`replaces` keeps the chart's thread), and saving marks the done squares.
On the owner's files: all 10 swaps, 28 % done. Tests: matcher, reader on a drawn list,
API through commit, real files (`STITCHHAVEN_TESTCHARTS`), e2e
`sh-pk-one-step-import.spec.ts` with made-up fixtures.

## Phase 0.8 (part 2): Pattern Keeper progress files (branch `pk-progress`, after `flosscross-pdf`)
ADR 0017. The owner sent a `.pk_progress` export and screenshots of Pattern Keeper's
per-thread counts (test folder, `progress-samples/pattern-keeper/`). New
`app/progress_import/pattern_keeper.py` (MessagePack, one entry per square) and
`POST /patterns/{id}/progress-import/file`; the import screen gets a **Pattern Keeper
progress file** choice that goes to the same check step. On the owner's file: 6,277
done squares and the per-thread counts left match Pattern Keeper exactly. Other apps'
files still wait for samples.

## FlossCross PDF reader (branch `flosscross-pdf`, from `main`)
ADR 0016. The owner sent a FlossCross "Pattern Keeper" PDF export (in the test folder,
`pk-exports/`). New `app/flosscross_pdf.py`, tried before type A: symbols matched by
glyph id, grid from the line lattice, pages placed by ruler numbers, colours from the
shipped thread table. The owner's chart: 150 × 150, 25 threads, every square right.
Tests on made-up FlossCross-style PDFs (one page, two pages, no rulers, other PDFs,
upload); a real-file test runs when `STITCHHAVEN_TESTCHARTS` is set.

## Phase 0.9 (part 1): engine D, photos and scans (branch `phase-0.9`, from `main`)
ADR 0015. Built:
- `app/engine_d/`: page finding and straightening, grid lines with per-line lean,
  lighting correction, square cutting, grouping by symbol and/or colour, unsure squares.
- Pictures always, and scanned PDFs, go to engine D after upload; the import wizard is
  pre-filled (type D): grid size, one palette row per symbol with its picture, empty DMC
  codes, unsure squares. Warning when squares are too small in the picture.
- `tests/synth_chart.py` draws test charts and "photographs" them (known answers).
  Tests: symbol, colour and colour-only charts, flat and photographed, 10-30 symbols
  with lookalikes, same-colour threads, no grid, scanned-PDF check, API, small photo.
  e2e `sh-phase09-photo-import.spec.ts` with a made-up photo.
- Guide: docs/guide/photo-charts.md.
- Still to do in 0.9: legend reading (Tesseract), symbol gallery (merge/split groups),
  multi-page charts, checks on real photos (needs the owner's charts, OWNER-TODO 7).

## Phase 0.8 (part 1): progress importers (branch `phase-0.8`, from `main`)
ADR 0014. Built (the owner has no sample files yet, so app file adapters wait):
- Statistics → **Import progress**: screenshot of another app, or photo of a highlighted
  paper chart. Four draggable corners (with magnifier and nudge arrows), which rows and
  columns are in the picture, then a check screen: preview, move-by-a-square buttons
  (with a suggested shift for screenshots), per-colour counts against the other app's,
  leave out unsure squares, then **Add** as one change and **Undo import**.
- Server: `app/progress_import/` (corner mapping, finished-square detection, sources
  list), `POST /patterns/{id}/progress-import/picture`, `source` on progress sync
  (`import:<app>`, not counted as today, doesn't move the last-stitch marker). The
  activity history now leaves out imports and chart edits.
- Five app file adapters listed as "coming later" until samples are in
  `progress-samples/` (OWNER-TODO 7).
- Tests: synthetic screenshots (light, dark, one-grey fill, off-by-one row) and a
  tilted, unevenly lit highlighter photo; API; e2e `sh-phase08-progress-import.spec.ts`.
- Guide: docs/guide/importing-progress.md.

## Phase 0.7: Create mode editor and outputs (branch `phase-0.7`, from `main`)
ADR 0012. Built:
- **Symbols:** "StitchHaven Symbols" font (100 symbols from DejaVu Sans Bold,
  `tools/build_symbol_font.py`), assignment rules (`app/symbols.py`), choosing a
  symbol per thread in the editor with a look-alike warning, "remember my symbols",
  and a printable test sheet at 11/14/18 count (Settings → Chart symbols).
- **Downloads** (`app/exports/`, `app/api/exports.py`): Pattern Keeper PDF, print PDF,
  PNG, CSV thread list; OXS was already complete. Statistics → Download.
- **Editor** (`ShChartEditor.tsx`, `pattern/shEditor.ts`, `app/chart_edit.py`):
  pencil, fill, replace colour, select & move, half and quarter stitches, backstitch
  (join the dots), French knots, eraser, protect, layers (show/lock per stitch kind),
  trace over a picture, undo/redo, Symbols/Colour/Stitched views. Save keeps progress
  on unchanged squares and says first how many marks would be cleared.
- Create: **Touch up first** opens the new chart in the editor.
- Guide: docs/guide/editing-and-downloads.md.
- 255 symbols (owner's request, ADR 0013): charts can have up to 255 threads; long PDF
  keys repeat their heading on each page; the PDF reader tells a long key from a chart.

Done when:
- [x] Generated PDFs: symbols are real text; StitchHaven's PDF reader reads both PDFs
  back with every stitch correct (`tests/test_chart_pdf.py`, Letter and A4).
- [ ] Owner prints the symbol test sheet at 14 and 18 count (OWNER-TODO 12).
- [ ] Pattern Keeper PDF imports on Android with no fixing (OWNER-TODO 12).

## Next step (phase 0.1, done)
- Read results of the full suite / e2e / image build; fix anything; tick the Done-when
  list in this file; then start Phase 0.2 on branch `phase-0.2` (from `phase-0.1`).

## Phase 0.2: suite look (branch `phase-0.2`, done except device checks)
Built:
- gestures (one finger marks, two fingers move), lock, Undo in the header;
- tokens and bundled fonts (`stitchhaven.css`), amber highlight ring, fill look, Settings → Chart;
- four sections, home top with the Continue card, Create/Threads placeholders;
- walkthrough, How it works, (?) help;
- iPhone key strip and five tools; full-screen tracker; ADR 0006; docs/guide/stitching.md.
- Fix found on the way: the API sent times without a time zone, so on a computer set
  to US time "recent activity" sorting and "x minutes ago" were wrong. All API times
  are now marked UTC.

Checks (2026-12-19, on vibe-code-haven):
- Local browser tests now work (Chromium needed fonts; `~/.local/pwlibs`, see
  RESOURCES.md). Full run on a clean server: 53 of 54 passed; the last one (recipe
  test) was fixed and passes on its own.
- New `sh-phase02-gestures.spec.ts` passes (50 pinch/pan gestures leave the count
  unchanged; drag marks; undo; lock).
- Pending (OWNER-TODO 5): feel on a real iPhone and iPad.

## Phase 0.3: formats and backups (branch `phase-0.3`, from `phase-0.2`)
Built:
- OXS import and export (`app/formats/oxs.py`): full, half with direction, 3/4 and
  quarter stitches as slots, backstitch, knots, palette.
- PCStitch 7 `.pat` and Pattern Maker 4.8 `.xsd` import, ported from stitchx (ISC),
  with stitchx's synthetic fixtures.
- `.stitchhaven` chart file (`app/stitchhaven_file.py`): chart, progress, history.
- Charts in several files / stitch-along parts (`app/chart_parts.py`, `chart_sources`).
- Web: chart files on the Import screen (no wizard, "Please check" list), Export
  (.oxs) and Export (.stitchhaven) on Stats, a Parts panel on Stats.
- ADR 0007, decisions-log lines, docs/guide/chart-files.md, OWNER-TODO 9.

Done when:
- [x] OXS → StitchHaven → OXS keeps every stitch, including slots, backstitch, knots
  (`test_formats_oxs.py` round trip).
- [x] `.stitchhaven` export → import into an empty server: identical chart, progress
  and history (`test_stitchhaven_file.py::test_round_trip_into_an_empty_server`).
- [~] 3 files into one chart, then part 4 without changing progress: passes with
  synthetic chart files (`test_chart_parts.py`); the same with real PDFs is pending
  (OWNER-TODO 9).

Not done (moved on, simplest approach kept):
- The PDF wizard's check screen is the inherited one (size, crop, key, palette edits).
  "Pick a symbol's thread from the key page" and a page-overlap preview aren't built;
  overlapping pages are handled when parts are added (main chart kept, count shown).

Checks: backend ruff + mypy clean; new tests (OXS 10, PAT 26, XSD 16, .stitchhaven 8,
parts 5) pass; frontend typecheck + build pass; new e2e `sh-phase03-chart-files.spec.ts`
(2 tests) passes locally.

Full backend suite on phase-0.3: 309 passed (2026-12-19).

## Phase 0.4: stitching comfort (branch `phase-0.4`, from `phase-0.3`)
Built:
- Server: `/api/settings` (day ends at, time zone, streak), parking marks, unpick
  flags, `/stats` by stitching day, timer sessions (`app/api/comfort.py`, `app/stats.py`).
- Tracker: Park (pin in a corner, jump-back chips, synced by polling), Unpick (red
  cross), next colour after finishing one, Go to last stitch (Continue card opens there),
  Wake Lock, long-press 10×10 fill, Apple Pencil rule, quarter slots drawn and
  markable, directional halves drawn, work area, centre/diagonal guides, every-10 line
  colour, overview map, timer.
- Stats: By day panel (today, streak, average, finish estimate, target, month view).
- Settings: Stitching day; Chart guides, line colour, overview.
- ADR 0008, decisions-log, docs/guide/stitching.md.

Done when:
- [x] A day stitched past midnight lands on the right day with "day ends at 3:00 am"
  (`test_stats_days.py::test_stitching_past_midnight_counts_for_the_evening_before`).
- [x] Parking marks sync between iPhone and iPad within a few seconds (e2e with a phone
  and a tablet browser: `sh-phase04-comfort.spec.ts`); on real devices: OWNER-TODO 5.
- [x] Backstitch segments can be marked one by one at close zoom (inherited, e2e
  `lot8-special-stitches.spec.ts` passes).

Not done (simplest approach kept): rotate/mirror view; free-form lasso (rectangle
select instead).

Checks: backend ruff + mypy clean, new tests pass (day stats 8, comfort API 5);
frontend typecheck + build; e2e for phase 0.2/0.4 and the tool help pass locally.

Full backend suite on phase-0.4: 322 passed (2026-12-19).

## Phase 0.5: threads and colour (branch `phase-0.5`, from `phase-0.4`)
Built:
- Colour maths (`app/colour.py`): sRGB / Display P3 ↔ Lab D65, CIEDE2000 (Sharma test
  data), calibration nudges; the same in `frontend/src/lib/shColour.ts`.
- DMC 525, Anchor 704 and 869 conversions from stitchx (ISC), as CSV + import script;
  loaded into `thread_catalogue` at startup.
- Calibration routes, readable `calibration/threads.csv` + `CHANGELOG.md` in the data
  folder; calibrated colours replace chart colours in every palette.
- Stash, shopping list (all charts' remaining needs minus stash, waste % setting),
  converter (`app/api/threads.py`, `app/shopping.py`).
- Threads screen: Shopping, My stash, Colours (colour card + "match to my card"),
  Convert. Settings: thread allowance. Display P3 canvas and swatches.
- COLOUR.md, ADR 0009, decisions-log, docs/guide/threads.md.

Done when:
- [x] `COLOUR.md` explains the whole pipeline; ADR 0009 written.
- [x] A calibrated correction changes the colour everywhere it is shown
  (`test_threads_api.py::test_a_calibration_changes_the_colour_everywhere`, e2e
  `sh-phase05-threads.spec.ts`).
- [x] Shopping list totals = sum of each project's needs minus the stash
  (`test_shopping.py`, `test_threads_api.py::test_shopping_list_is_what_charts_need_minus_the_stash`).

Not done: backstitch and blends' second thread in skein estimates; brands other than
DMC/Anchor; checking the colours on a real iPhone (OWNER-TODO).

Full backend suite on phase-0.5: 342 passed (2026-12-19).

## Phase 0.6: Create mode conversion (branch `phase-0.6`, from `phase-0.5`)
Built:
- `backend/app/create/`: colour-managed loading (ICC → sRGB → Lab, EXIF orientation),
  crop, lift, bilateral smoothing, Lab area-average shrink, background removal,
  eye-highlight protection, weighted k-means palette snapped to DMC (ΔE2000, calibrated),
  merges, majority filter, small-patch merge (lines kept), lone-stitch removal, Fix
  confetti, presets, quality report + stitchability check, fabrics with 3 suggestions.
- Routes `app/api/create.py`; pictures in the data folder; versions in `design_versions`.
- Web: Create wizard (Image → Size & fabric → Pick a version → Start stitching).
- ADR 0010, decisions-log, docs/guide/create.md.

Done when:
- [~] The 4 test images give Classic results under 1 % lone stitches with eye highlights
  kept: **passes on four synthetic pictures** (pet 0.18 %, face 0.03 %, cartoon 0.03 %,
  landscape 0 %; highlights kept in pet and face — `tests/test_create_pipeline.py`).
  Real photos pending: OWNER-TODO 7.
- [x] 160 × 128 in under 10 s on the home server CPU: about 1.3 s per version.
- [x] Quality report numbers are unit-tested (`tests/test_create_quality.py`).

Not done (see ADR 0010): colour families, ΔE 8 neighbour rule, skin/fur rules, face
detection, fractionals, auto backstitch, blends, mottled preview, "Touch up" (phase 0.7).

Full backend suite on phase-0.6: 364 passed (2026-12-19).

## Phase 0.6b: User accounts (branch `phase-users`, from `main`; owner's request)
Danny installed StitchHaven on Tower (19 Dec) and found there was no way to add
people. He chose private libraries with sharing, and both admin-added accounts and
invite links. ADR 0011.

Built:
- `app/ownership.py`: one owner filter on every chart, design and import-job query;
  new rows owned by whoever is signed in; old rows claimed by the first admin.
- `app/api/people.py`: admin accounts (add, disable, new password, admin on/off,
  remove keeping or deleting charts), invite links, "Share with…" (own copy).
- Disabled accounts can't sign in; full backup/restore admin-only.
- Web: Settings → People (admins), invite "Create your account" page, "Share with…" in
  the chart menu, "Shared by …" on shared charts. Guide: docs/guide/people.md.
- Unraid template now points at `:edge`.

Done when:
- [x] One person can't see, change, export or delete another person's chart by any
  route (`tests/test_people_api.py`, e2e `sh-people.spec.ts`).
- [x] An invite link creates one account and then stops working.
- [ ] Owner adds a second person on iPhone or iPad and shares a chart (OWNER-TODO 11).

## Next step
- Phase 0.9 part 2: legend OCR (Tesseract), symbol gallery, multi-page. Phase 0.8 file adapters when sample files
  arrive (OWNER-TODO 7).
