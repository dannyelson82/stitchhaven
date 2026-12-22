# StitchHaven report (22 Dec 2026)

Every phase in the plan (0.1 to 0.11) is built and merged. What's left is mostly yours:
checks on your iPhone and iPad, and a few decisions. All tests pass (612 backend tests,
plus the browser tests in GitHub's checks).

## What's built

- **0.1 Foundation:** sign-in, security, activity log, half and quarter stitches,
  Unraid template, guide.
- **0.2 The look:** one finger marks and two fingers move, lock, Undo, Daylight and
  Evening themes, the Stitch · Create · Threads · Stats sections, home page.
- **0.3 Formats and backups:** opens chart files from other apps, exports, backups.
- **0.4 Stitching comfort:** the features stitchers value most while stitching.
- **0.5 Threads and colour:** DMC and Anchor colour cards, your stash, shopping list.
- **0.6 Create:** turn a picture into a chart. Since then: readable lettering, kept
  details and shape, every fabric type and count, up to 1000 × 1000 stitches, and a
  full-screen view of each version.
- **0.6b Accounts:** several people, each with their own charts; sharing a copy.
- **0.7 Editor and downloads:** edit any chart without losing your marks; print PDF and
  a PDF for Pattern Keeper.
- **0.8 Progress importers:** Pattern Keeper files (with thread swaps), screenshots and
  photos of paper charts. Other apps' files wait for sample files from you.
- **0.9 Photos and scans of charts:** reads the grid and the key from photos, also a
  chart spread over several photos.
- **0.10 Local AI (optional):** connects to your own Ollama. Adds "Review my preview",
  subject finding and background removal in Create. Two AI ideas, reading the key and
  doubtful squares, were measured and not added: the built-in reader did better.
- **0.11 Extras:**
  - **Watch folder:** charts you drop into `/charts` get read by themselves.
  - **Your own API key:** each person has their own (Settings → **API key for AI
    agents**).
  - **MCP endpoint:** an AI assistant can make a chart from a picture and edit it.
    How to connect: `docs/guide/agents.md`.
  - **Check for fixes from CrossStitchHelper**, the project StitchHaven started from:
    it has had no changes since the start.

## Not built, on purpose

- **Shared progress on one chart** ("if wanted" in the plan): waiting on your decision
  (OWNER-TODO 13).
- **Connecting from the Claude website:** it would need StitchHaven reachable from the
  internet. Claude Code and other assistants on your own machines work now.
- **Faster Create on big charts:** ready in draft PR #33, waiting for you to test it.

## Decisions

Each one is in `decisions-log.md`, with the full reasoning in `docs/adr/` 0001–0035.

## Waiting on you

See [OWNER-TODO.md](OWNER-TODO.md).
- Device checks: items 4, 5, 10, 11 and 12.
- Real chart files: item 9.
- Sample files: item 7.
- Decisions: item 6 (the six test PDFs) and item 13 (shared progress).

Also on GitHub:
- **#7 and #8:** automatic library updates. #8 needs a test first.
- **#11:** an idea for a phase 0.12 (pattern sources).

## First three things to do

1. Update StitchHaven on Unraid: **Docker** → StitchHaven icon → **Update** (or
   **Force update**).
2. Do the iPhone and iPad check, OWNER-TODO item 5, then 10. Tell Claude what happened.
3. Answer the two decisions: item 6 (keep or remove the test PDFs) and item 13 (shared
   progress, yes or no).
