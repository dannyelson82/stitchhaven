# 0033: Watch folder

- Status: accepted
- Date: 2026-12-21

## Context
SPEC §3 and phase 0.11: an optional read-only `/charts` folder whose charts are
imported automatically. The Unraid template has had the empty slot since phase 0.1.

## Decision
- **What is read:** PDF, PNG and JPEG files anywhere in the folder, except hidden files
  and folders. `STITCHHAVEN_WATCH_DIR` (default `/charts`); ignored if it isn't there.
- **When:** at startup and every `STITCHHAVEN_WATCH_INTERVAL_MINUTES` (5). An admin can
  press **Look now**. A file changed in the last 60 seconds waits (it may still be
  copying).
- **Once only:** table `watched_files` (migration 0009) remembers each path with its
  size, time and SHA-256. An unchanged path is skipped without reading it; a renamed,
  moved or re-copied file is known by its SHA-256 and isn't imported again. Removed
  charts stay remembered.
- **How:** the file is copied into a new import job made exactly like an upload
  (`register_job`, moved out of `create_import`) and read by the same detection.
  Nothing is committed by itself: charts wait on the Import screen, **From your watch
  folder**, and **Check and import** opens the usual wizard. Reading is never trusted
  blindly (CLAUDE.md), so a person checks every chart.
- **Whose:** the first admin who can sign in. Others get charts through **Share with…**.
- **Never writes** to the folder (mounted read-only; nothing in the code opens it for
  writing).
- **Remove** deletes the import job (audited, `watch_folder.removed`); the file stays.

## Consequences
New table and migration. Charts dropped into the folder appear in the list without
any upload. A folder with hundreds of PDFs is read one file at a time, a few seconds
each, in the background.
