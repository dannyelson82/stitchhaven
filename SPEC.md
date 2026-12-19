# StitchHaven — Build Spec (Unraid-hosted)

> **Status (19 Dec 2026):** this is the November 2026 spec, rebuilt from the planning chat.
> The phase table in §10 is replaced by `docs/plans/ROADMAP.md`, and
> `docs/plans/SPEC-ADDENDUM-2026-12.md` adds later decisions (Create mode, storage, colour,
> design). Where they conflict, the addendum wins. Development now happens in the
> owner's development container on the server (details in `LOCAL_NOTES.md`).

> Self-hosted cross-stitch chart tracker for Unraid, part of the Haven suite
> (PlanHaven, ReelHaven, BackupHaven). StitchHaven turns PDF charts, scans and photos
> into interactive charts you stitch from on iPhone/iPad. It installs to the home screen
> and works offline.
>
> This is an original app. Never use "Pattern Keeper", or anything that looks like it, in the
> name, icon, UI or docs. We do read and write the open **OXS** format, which other
> trackers (including Pattern Keeper) also read.
>
> Put this file in the repo as the starting point for `ARCHITECTURE.md`. Server-specific
> details (IPs, GPU model, container names) belong in the gitignored `LOCAL_NOTES.md`, never here.

---

## 1. Key decision: fork, don't start from scratch

A close match already exists: **CrossStitchHelper**
(`github.com/matthieuEv/CrossStitchHelper`, MIT). It is a self-hosted cross-stitch tracker
that runs in Safari on iPhone/iPad, installs to the home screen, and works offline. It uses
the same stack as the Haven apps:

| | CrossStitchHelper | Haven apps (ReelHaven/BackupHaven) |
|---|---|---|
| Backend | Python, FastAPI, SQLAlchemy, Alembic, SQLite | same |
| Frontend | React + TypeScript + Vite, PWA (vite-plugin-pwa), Dexie/IndexedDB | React + TS + Vite + **Mantine** |
| Packaging | One Docker image, backend serves the built frontend, `/api/health` | same, GHCR, Unraid XML template |
| PDF engine | PyMuPDF + pdfplumber | n/a |

What it already does:

- **Vector PDF import engines:**
  - *Type A*: charting-software exports where an embedded symbol font has one glyph per colour, and the text legend is authoritative.
  - *Types B/C*: DMC-style charts built from coloured rectangles plus vector symbol paths, including split colour/symbol grids and pages whose layout varies.
  - *Type E*: grids made of reused bitmap tiles, handled as a closed-catalogue image classifier.
- **Manual import wizard** for any PDF or image: crop, set dimensions, palette, paint areas.
- **Reusable "recipes"**: a file fingerprint per publisher/software, so a second chart from the same shop imports almost instantly.
- **Canvas tracker**: tap, drag and rectangle marking, colour highlight, "all of this colour in view", pinch zoom, tested on 45,900-cell grids.
- **Offline**: IndexedDB queue with versioned-delta sync back to the server.
- **Stats** (overall/per colour, skeins, history), `.cshp` export, daily auto-backups, and real fixture tests.

What it deliberately **doesn't** do, and StitchHaven adds:

- **Photo/scan import** ("type D"). They dropped it because full computer vision was too unreliable without help. StitchHaven brings it back with OpenCV plus **local AI models** (§6).
- **Haven suite fit**: Mantine UI, auth model, Unraid template, ADRs, guide docs, optional MCP.
- **More file formats**: OXS, Pattern Maker XSD, PCStitch PAT.
- Apple Pencil, a stitching timer, and parking markers (now planned; see the addendum).

**Repo setup**
1. Create `github.com/dannyelson82/stitchhaven` as a fork-by-import of CrossStitchHelper. Keep full history, and add an `upstream` remote so parser fixes can be pulled in.
2. Keep the MIT copyright notice for the inherited code in `NOTICE`. New code and the project as a whole are licensed **GPL-3.0-or-later** to match ReelHaven/BackupHaven (see ADR 0001 below).
3. Upstream merges are manual and selective, mostly `backend/app/type_*.py`, `grid_lines.py`, `fingerprint.py` and fixtures. Record each one in `docs/upstream-sync.md`.
4. If a parser fix is general, offer it back upstream as a pull request.

---

## 2. Other projects to reuse

| Project | License | What to take | How |
|---|---|---|---|
| **Kate-nc/cross-stitch** ("stitchx", JS, client-side) | ISC | OXS import/export, Pattern Maker `.xsd` and PCStitch `.pat` importers with their documented limits; DMC (525 entries with Lab/OKLab) and Anchor catalogues; DMC↔Anchor conversion table with confidence labels; scanned-PDF raster approach (`pdf-raster-chart.js`: grid from line periodicity, cells by colour or symbol shape); PDF key reader; tracker ideas (parking, work areas, wake lock, sessions) | Port the logic to Python (importers, catalogues) or reuse the JS in the frontend where it already fits. Credit it in `NOTICE`. |
| **embroidery-space/xsp-specs** | check repo | Written specs for OXS/XSD and related formats | Reference for the format importers |
| **embroidery-space/embroiderly** (Rust) | GPL-3.0 | Reference XSD/OXS reader | Reference only. Compatible with GPL-3.0 if we ever copy code. |
| **OpenCV** (`opencv-python-headless`) | Apache-2.0 | Perspective correction, line detection, thresholding, connected components | Python dependency |
| **scikit-learn** | BSD | HDBSCAN/k-means clustering of cell crops and colours | Python dependency |
| **ONNX Runtime** | MIT | Runs the bundled symbol-embedding model on CPU (CUDA build optional) | Python dependency |
| **DINOv2-small** (exported to ONNX) | Apache-2.0 | Image embeddings for clustering symbol crops from photos/scans | Bundled in the image (~90 MB), see §6 |
| **Tesseract** (`tesseract-ocr` + `pytesseract`) | Apache-2.0 | Non-AI OCR fallback for legends and ruler numbers | apt package in the image |
| **Ollama** (user's existing container) | MIT | Runs the local vision/OCR models | External service over HTTP, never bundled |

**Licensing note:** PyMuPDF (already used by CrossStitchHelper) is **AGPL-3.0**. A GPL-3.0 project may use it, but the distributed image then carries AGPL terms: anyone who uses the app over a network must be able to get the source. The repo is public, so that's already true. State this in `NOTICE` and ADR 0001. If AGPL ever becomes a problem, pdfplumber/pdfminer.six (MIT) can replace PyMuPDF for extraction, with pdf.js or pypdfium2 for rendering.

---

## 3. Product scope

### Does
- Import a chart from: vector PDF, scanned/image-only PDF, photo or screenshot, OXS, XSD, PAT, `.cshp`.
- Show a review screen before anything is saved: chart next to source, flagged cells, legend matches, and a check against the counts stated in the source.
- Track stitching on iPhone/iPad (and desktop browser) with marking, highlighting, undo, parking, sessions/timer and stats, offline-first.
- Run fully on the user's server. No cloud calls, ever, unless the admin configures one explicitly.
- Optional local AI that makes hard imports (photos, scans, odd PDFs) mostly automatic.
- **Added Dec 2026:** Create mode (photo → DMC pattern), thread stash and shopping list, print PDF, progress import from other apps. See the addendum.

### Doesn't (v1)
- ~~Design patterns or convert photos of pictures into charts~~ — **now in scope** as Create mode (addendum §4).
- Sell or share patterns, or anything social.
- Native App Store app (the PWA is the iPhone/iPad app).
- Multiple users with separate progress. Still open; the auth model allows it later.

---

## 4. Architecture

```
iPhone / iPad (Safari, home-screen PWA)
  React + TS + Vite + Mantine shell
  Canvas tracker (from CrossStitchHelper)
  IndexedDB: chart cache + pending-marks queue  ──HTTPS──►  StitchHaven container (Unraid)
                                                          FastAPI (uvicorn)
                                                          ├─ REST API + static frontend
                                                          ├─ Import workers (process pool)
                                                          │   ├─ vector engines A / B-C / E
                                                          │   ├─ raster engine D (OpenCV + ONNX)
                                                          │   └─ file-format importers
                                                          ├─ AI provider interface ──HTTP──► Ollama (optional)
                                                          ├─ SQLite (/config/stitchhaven.db)
                                                          └─ /config/files (originals, renders, backups)
```

- **One container**, one port (**7373**, following ReelHaven 7171 and BackupHaven 7272).
- **Import runs as background jobs** with progress shown in the UI (WebSocket or polling), so a 30-page PDF or an AI pass never blocks a request. Limit concurrency to fit the CPU (default: 2 import workers).
- **Volumes:** `/config` (DB, settings, originals, renders, backups, model cache). Optional read-only `/charts` so the user can drop PDFs into a share for auto-import (watch folder, later phase).
- **Frontend:** move the app shell, settings, library, import wizard and stats to **Mantine** to match the suite (theme in `frontend/src/theme.ts`). The tracker layout now follows the approved design (addendum §1); keep CrossStitchHelper's canvas renderer and touch handling as the base, since they're already tuned for iOS.

### HTTPS is required for offline use
iOS only allows service workers (offline mode and proper home-screen install) on **HTTPS**. Over plain `http://<server-ip>:7373` the app works online-only. Supported setups, documented in `docs/guide/remote-access.md`:
1. **Tailscale Serve** (recommended: private, automatic certificates, works away from home).
2. A reverse proxy (Nginx Proxy Manager, SWAG) with a real certificate on a LAN/VPN hostname.
3. Public exposure through a tunnel is possible but **not recommended**. If used, it requires an admin password (§7).

---

## 5. Import pipeline

### 5.1 Routing
```
file in
 ├─ .oxs / .xsd / .pat / .cshp / .stitchhaven  → format importer (exact, no guessing)
 ├─ PDF
 │   ├─ recipe fingerprint match → apply saved recipe (fast path)
 │   ├─ vector content in grid area → engine A, B/C or E (CrossStitchHelper)
 │   └─ image-only page(s)        → render at 300–400 dpi → engine D
 └─ JPEG / PNG / HEIC / WebP      → engine D
```
Every route ends in the **same review screen**, and nothing is saved until the user confirms.

### 5.2 Vector engines (inherited)
Keep CrossStitchHelper's engines and their rule that **nothing is hard-coded per fixture**. StitchHaven adds:
- **Self-check against the source:** many PDFs print per-colour stitch counts and chart dimensions. Compare the parsed result to them and show mismatches as warnings (Kate-nc's importer does this; port the idea).
- **AI layout hint (optional):** when no engine reaches confidence, a vision model looks at a rendered page and suggests the grid's bounding box, the page's position in a multi-page layout (from ruler numbers) and where the legend is. These are only *starting values* for the manual wizard.

### 5.3 Engine D: photos and scans (new)
Every step can be done by hand. AI only makes steps faster.

1. **Normalise:** EXIF rotation, HEIC→PNG, downscale large photos.
2. **Find and straighten the page:** OpenCV contour/quad detection and a perspective warp. The user can drag the 4 corners. For booklets: dewarp curved pages with a simple cylindrical model (stretch goal).
3. **Find the grid:** binarise (adaptive threshold), then project dark pixels onto each axis. The pitch comes from the autocorrelation peak, the phase from the heavy every-10 lines. Allow sub-pixel pitch, and fit pitch per region on photos so lens distortion doesn't drift the grid. Show the grid overlay; the user can nudge, add or remove lines.
4. **Cut cells:** one crop per cell with a small inset, normalised to 32×32.
5. **Classify cells:**
   - *Colour-block charts:* cluster mean Lab colour (ΔE2000 threshold), then match clusters to legend swatches.
   - *Symbol charts:* get a **DINOv2-small embedding** for every crop (ONNX, batched), cluster with HDBSCAN, and treat empty cells as their own cluster. Plain perceptual hash first; embeddings only when the hash clusters are messy.
   - *Symbol on colour:* use both, giving symbol identity priority.
6. **Read the legend:** OCR the key area with Tesseract (always available) or the **OCR model** in Ollama (better on photos and small print) into rows of symbol crop, brand, code, name and strands. Match legend symbol crops to grid clusters using the same embedding.
7. **Settle doubtful cases with the vision model (optional):** for clusters that don't match a legend entry, or cells far from their cluster centre, send the vision model a small batch of cell crops plus the candidate legend symbols. Ask for strict JSON (`{"cell_id": ..., "symbol_index": ..., "confidence": ...}`). Its answers are proposals and are always shown as "AI-suggested" in review.
8. **Review:** cluster gallery (one row per symbol with sample crops, merge/split), low-confidence cell walker, legend editor, side-by-side with the source. The user's fixes feed a per-chart "corrections" table, so re-running the import keeps them.

### 5.4 File-format importers (new)
- **OXS** (Open Cross Stitch XML): import and export, including fractional stitches, backstitch and knots where present. Export means a chart imported from PDF can go to any other tracker.
- **Pattern Maker `.xsd`**, **PCStitch `.pat`**: port from Kate-nc's importers with their documented version limits, and show unsupported features as review warnings.

### 5.5 Recipes (inherited, extended)
After a successful import, save the fingerprint (page size, fonts, template labels), engine choice and settings. With AI enabled, also store the layout hints the user confirmed.

---

## 6. Local AI

**Rules (binding):**
1. **Optional.** Every feature works without AI. AI only makes import faster on hard inputs.
2. **Local by default.** Providers are the user's own **Ollama** or any **OpenAI-compatible** server (LM Studio, llama.cpp server, vLLM, LocalAI). Use the same provider interface as PlanHaven §11 (copy it; don't depend on PlanHaven). Commercial APIs are off and hidden unless the admin turns on an "allow cloud providers" switch.
3. **Never authoritative.** AI output is a proposal, stored with `source = "ai:<model>"` and shown as such in review. Text in the PDF beats OCR, OCR beats a vision-model guess, and the user beats everything.
4. **Bounded:** timeouts, batching (≤ 32 crops per call), results cached by `(file hash, step, model)`, and a per-import token/time budget shown in the job log.
5. **Health check:** Settings → AI shows each configured model, its reachability and a "test on sample" button.

### 6.1 Model roles

| Role | Default | Where it runs | Fallback without it |
|---|---|---|---|
| Symbol embeddings (clustering) | DINOv2-small, ONNX | **Inside StitchHaven**, CPU (CUDA if the GPU is passed through) | Perceptual hash + pixel correlation |
| Legend/ruler OCR | `glm-ocr` (dedicated document-OCR model) | Ollama | Tesseract (bundled) |
| Layout hints + cell adjudication | `qwen3-vl` (pick size by VRAM: `4b` for ~6 GB, `8b` for ~10–12 GB; `2b` for CPU-only, slowly) | Ollama | Manual wizard / user decides |

- Model names are **settings**, not code constants. Ship a tested default list in `docs/guide/ai.md` and update it when better local models appear.
- Prompts live in `backend/app/ai/prompts/` as versioned files with JSON-schema outputs, and are tested against recorded responses (no live model in CI).
- Check each model's license before recommending it in the guide.

### 6.2 GPU
- StitchHaven itself needs no GPU. ONNX on CPU embeds a few thousand 32×32 crops in seconds.
- The heavy models run in **Ollama**, which uses the server's GPU. StitchHaven just calls it over HTTP.
- An optional CUDA flavour of the image (`:cuda` tag) can come later if CPU embedding is ever a bottleneck. Not in v1.

---

## 7. Auth and security (Haven conventions)

Follow ReelHaven's model (its ADRs 0006, 0011, 0012, 0013):
- **First-run setup** creates the admin account before anything else.
- Session login. An optional **trusted-local-network bypass** setting (note: the owner reaches the server remotely over Tailscale, so don't rely on LAN bypass; see `LOCAL_NOTES.md`).
- **API key** for scripts and future integrations, stored hashed and redacted in logs.
- Upload limits (size, page count, pixel count). PDFs are parsed in a worker process with resource limits. Never execute anything embedded in a file.
- Audit log table from the start.
- `SECURITY.md` like the other Haven apps.

**Optional, later phase:** an MCP endpoint (`/mcp`, tools prefixed `stitchhaven_`: list charts, progress, stats, import status) using PlanHaven's OAuth approach, so Claude/local assistants can answer "how far am I on the fox chart?".

---

## 8. Data and backup

- Inherit CrossStitchHelper's compact grid/progress codec and versioned-delta sync. Marks merge by **union of marks plus an ordered log of un-marks**, so two devices never lose stitches.
- Originals are kept so a chart can be **re-imported** when engines improve; progress moves over by cell position.
- Daily auto-backup (keep 14, inherited) to `/config/backups`, plus manual JSON / `.cshp` / OXS / `.stitchhaven` export.
- `/config` lives under `appdata`, so the user's existing appdata backup (and BackupHaven) covers it.
- Storage additions (fractional slots, blends, catalogue, parking, designs, stash…): addendum §2.

---

## 9. Unraid template (`unraid/stitchhaven.xml`)

Copy `unraid/reelhaven.xml`'s structure:
- Name `StitchHaven`, repository `ghcr.io/dannyelson82/stitchhaven:latest`, icon `assets/icon.png`, category `Productivity: Tools:`.
- WebUI `http://[IP]:[PORT:7373]/`
- Paths: `/config` → `/mnt/user/appdata/stitchhaven` (required); `/charts` → optional watch folder (read-only).
- Variables: `PUID` 99, `PGID` 100, `UMASK` 022, `STITCHHAVEN_AI_PROVIDER` (none/ollama/openai), `STITCHHAVEN_AI_URL` (e.g. `http://<server>:11434`), model-name variables (advanced). AI settings can also be set in the UI; the UI wins.
- Overview text: what it does, the HTTPS-for-offline note, and that AI is optional and needs a separate Ollama container.

Image: Debian-slim based like the other Haven images (ADR 0009 equivalent), built only by GitHub Actions to GHCR. Tags: `edge` on main and `latest` on release. Include healthcheck.

---

## 10. Build phases

**Replaced by `docs/plans/ROADMAP.md`** (19 Dec 2026).

---

## 11. Testing

- **Keep and extend CrossStitchHelper's fixture suite** (6 fixtures across engines A, B/C, E).
- **User charts stay out of the repo** (copyrighted). Put them in the test-charts folder on the server (see `LOCAL_NOTES.md`), like ReelHaven's test media. Commit only derived expectations (dimensions, palette codes, per-colour counts) and, where harmless, synthetic or generated fixtures.
- **Synthetic charts for engine D:** generate charts (use an image-to-chart tool such as `IgorVaryvoda/cross-stitch` or `Zechtitus/chartify` in the test tooling, or StitchHaven's own Create mode once built), print them to PDF, render and "photograph" them with perspective, blur, lighting and JPEG noise. That gives photo tests with **known ground truth** and no copyright problem.
- **Accuracy report:** `scripts/eval_imports.py` runs every fixture and outputs cell accuracy, legend accuracy and time, with AI off and on. CI runs the AI-off set; AI-on runs locally against Ollama and the results go in `docs/calibration/`.
- **AI tests** in CI use recorded model responses only.
- **Device tests:** CrossStitchHelper couldn't test on a real iPhone. The owner has one, so each phase includes a short manual iPad/iPhone checklist (install, offline marking, reconnect sync, pinch/pan smoothness on the largest fixture).

---

## 12. Open questions for the owner

1. Separate progress per person (e.g. two people stitching on one server)? **Still open.**
2. Print mode? **Answered: yes** (addendum §6).
3. Thread stash/inventory? **Answered: yes** (addendum §1–2).
4. Should a PlanHaven project be able to link to a StitchHaven chart (e.g. gift projects)? **Still open.**

---

## 13. Notes for Claude Code (seed for `CLAUDE.md`)

- Read `ARCHITECTURE.md`, `SECURITY.md` and `docs/adr/` first. Changes to decisions go through a new ADR, approved by the owner.
- Work in phase order (`docs/plans/ROADMAP.md`). Plan each phase with the owner in `docs/plans/` before coding.
- One branch + PR per chunk, CI must pass, squash merge, conventional commits, signed.
- Document user-facing changes in `docs/guide/` in the same PR.
- Never commit secrets, real chart files, or personal infrastructure details (IPs, hostnames, container names, GPU model). Those go in `LOCAL_NOTES.md` (gitignored).
- No sudo, no Docker socket. Images are built by GitHub Actions only.
- Parser and clustering logic stay pure functions with thorough tests.
- AI output is never written as fact. It's always tagged and shown in review.
- The owner has very little coding experience: give exact numbered steps for anything they must do themselves, and explain things in plain language.
