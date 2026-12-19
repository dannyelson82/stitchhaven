# 0010: Create mode conversion (picture → chart), CPU only with numpy and Pillow

- Status: accepted
- Date: 2026-12-19

## Context
Phase 0.6 (addendum §4) turns a picture into a DMC chart: wizard steps 1–3, pipeline
stages 1–9, quality report, presets, compare 3 versions, Fix confetti. Addendum §4.6
lists OpenCV, scikit-image, scikit-learn and colour-science as possible tools.

## Decision
1. **Only numpy and Pillow** (both already in the image; numpy is now declared). k-means,
   CIEDE2000, bilateral smoothing, patch labelling and the clean-up are written in
   `backend/app/create/` as small pure functions. No OpenCV / scikit-* / colour-science:
   smaller image, no native build trouble on slim images, and the maths stays testable.
   A 160 × 128 version takes about 1.3 s on the home server's CPU (target: under 10 s).
2. **Colour management:** the embedded ICC profile is converted to sRGB with littleCMS
   (Pillow ImageCms, perceptual intent), then to Lab. Thread colours are inside sRGB, so
   gamut-mapping P3 to sRGB loses nothing that matters for matching. Untagged = sRGB.
   EXIF orientation is applied. HEIC isn't read (iOS hands Safari a JPEG when uploading).
3. **Pipeline:** resize to 4× the stitch size → contrast/saturation lift → bilateral
   smoothing in Lab → 4×4 area average in Lab → eye-highlight protection (small bright
   spots in dark surroundings) → weighted k-means in Lab plus the darkest, lightest and
   protected colours → snap to DMC by ΔE2000 (calibrated values) → merge colours under
   ΔE 5 (Detailed: 3), rare colours (< 30) and down to the preset's limit → 3×3 majority
   filter → small patches into the longest-border neighbour (1-wide lines of ≥ 3 kept) →
   lone stitches into their most common neighbour. Squares within ΔE 5 of the fabric,
   and a removed background, stay unstitched.
4. **Background removal (CPU fallback):** flood fill from the border through colours
   within ΔE 7 of the border's median; skipped when under 40 % of the border matches.
5. **Versions** are stored as `design_versions` (grid, palette, protect mask, settings),
   so Fix confetti and Start stitching use exactly what was shown. Pictures stay in the
   data folder (`designs/<id>/original`), never in git; deleting a design is audited.
6. **Presets:** Beginner (12 colours, min patch 8), Classic (25, min patch 4), Detailed
   (50, min patch 2, merge ΔE 3), Pixel art (exact pixels, snapped to DMC, no clean-up).
   The wizard shows Beginner / Classic / Detailed.

## Not done in this phase (simplest approach kept)
Colour families (3–5 shades per main colour), the "neighbouring areas differ by ΔE 8"
rule, skin/fur rules, matching eye sizes, face detection, fractionals (off by default),
automatic backstitch, blends/two-colour patterns, mottled fabric preview. Face and
subject detection come with local AI (phase 0.10); hand tools with the editor (0.7).

## Consequences
- Results on real photos are unchecked until test photos exist (OWNER-TODO 7); the
  Done-when checks run on four synthetic pictures drawn in `tests/create_images.py`.
- To undo: remove `app/create/`, `app/api/create.py`, `app/data/fabrics.csv` and the
  web `ShCreateScreen` / `shCreate.ts`.
