# 0004: Chart storage additions

- Status: accepted
- Date: 2026-12-19

## Context
SPEC-ADDENDUM-2026-12 §2 lists what the tracker and Create mode need beyond
CrossStitchHelper's model: fractional stitches with direction, blends, a shared thread
catalogue, fabric per chart, parking, unpick flags, event source/device, last-stitch
marker, stitching sessions, several source files per chart, designs and their versions,
stash, symbol memory and user settings. CrossStitchHelper keeps half and quarter
stitches as one colour per cell, with no direction or corner.

## Decision
- **Keep the inherited model and add to it** (migration `0007_chart_storage`, on top of
  upstream's chain and `0006_auth`). New tables live in `app/models_stitch.py`; new
  columns on inherited tables are marked "StitchHaven:" in `app/models.py`.
- **Fractional stitches:** each cell has 4 quarter slots, one per corner leg (0 TL,
  1 TR, 2 BL, 3 BR). `grids.layer_slots` holds 4 uint16le palette indices per cell;
  `progress.bitmap_slots` 1 bit per slot (index = cell × 4 + slot). A half stitch keeps
  its colour in the inherited `layer_half` and gains `layer_half_dir` (1 byte per cell:
  0 none, 1 "/", 2 "\"). A 3/4 = a half plus one slot in the same colour; petite stitches
  use the slots. Progress sync gets a new op layer, `slot`. Upstream's `layer_quarter`
  (colour without corner) stays for old charts.
- **Blends:** a palette entry gets an optional second thread (`blend_brand`,
  `blend_code`, `blend_strands`).
- **Thread catalogue:** `thread_catalogue` (brand, code, name, Lab D65 master, derived
  sRGB and Display P3, calibrated Lab, checked date and person, source, notes). Palette
  entries may point at it (`catalogue_id`). Filled in phase 0.5.
- **Events:** `progress_events` gets `device`, `source` (`user` or `import:<app>`) and
  `counts_for_today`. Daily stats are always computed from events, never stored.
- **Stitching sessions** are `stitch_sessions`, so they're never confused with login
  sessions.
- **Per-person tables** (`stash`, `symbol_memory`, `user_settings`, `designs`) use a
  nullable `owner_id`, like `patterns`.
- Limits stay as in the addendum (500 × 500 to start, 2 bytes per cell on the server).

## Consequences
- Upstream merges touching `models.py` will conflict only around the marked blocks.
- Whole-instance JSON backups carry the new columns (optional fields, so older backup
  files still restore).
- The tracker UI for slots, parking, unpick flags and sessions comes in phase 0.4; the
  catalogue data in 0.5; designs in 0.6.
