# 0030: Create mode — the tidy-up keeps detail, charts keep their shape, full-screen view

- Status: accepted
- Date: 2026-12-21

## Context
The owner: "the conversion is killing details", "the proportions are not kept
properly", and "I want to preview the generated images full screen in Pick a version".

Measured on the owner's poster (450 across, 100 colours): straight after colour
matching the faces, glasses, pupils, moustaches and outlines are all there (mean ΔE2000
to the picture 4.2). The tidy-up then removed them: merging small patches into their
neighbour took the error to 5.6–7.3 and left 2.5–6.4 % of stitches more than ΔE 20 off
the picture. A one-stitch dark outline is a "small patch" just like a speck of
confetti, so it was merged into skin.

The size limit is 500 × 500 stitches. A 3 × 4 poster at 450 across wants 600 down; the
height was clamped to 500 and the picture squashed into 450 × 500.

## Decision
- **Detail limit** (`Preset.detail_delta_e`): every tidy-up step (majority smoothing,
  small-patch merging, lone-stitch removal) only changes a stitch to a colour within
  that ΔE2000 of its own colour, and never to bare fabric. Confetti (a close shade)
  still merges; a dark line, a pupil or a badge letter has no close neighbour and
  stays. Limits: Beginner 25, Classic designer 20, Detailed 18. On the poster, stitches
  more than ΔE 20 off fall from 6.4 / 5.0 / 2.6 % to 2.5 / 0.9 / 0.2 %; lone stitches
  stay under 1 % (0.37 / 0.57 / 0.77 %), with a few more thread changes per row.
  Patches that blend into a close colour (`blend_patch`, ADR 0021) are unchanged.
- **Lettering on bare fabric**: letters the colour of the fabric (cream on cream) were
  left out of the ADR 0029 protection because they aren't stitched; they are protected
  too now, so thin bars and dashes aren't filled in.
- **Shape**: with **Keep the picture's shape** on, a picture that would be taller than
  500 stitches gets a smaller width instead (375 × 500 for the poster), and the size
  step says so. A very wide picture is trimmed rather than stretched to the 20-stitch
  minimum height.
- **View full screen** in Pick a version: the three versions at full size, with zoom
  (buttons, pinch, scroll, double-click), drag to move, arrow keys between versions and
  **Use this version**.

## Consequences
- Charts look much more like the picture; slightly more thread changes.
- Versions made before this change are not redone.
- To undo the detail limit, set `detail_delta_e=None` on the presets.
