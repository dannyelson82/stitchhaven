# Colour in StitchHaven

How StitchHaven stores, shows, corrects and matches thread colours. Decision record:
[ADR 0009](docs/adr/0009-threads-and-colour.md). Code: `backend/app/colour.py`,
`backend/app/threads.py`, `frontend/src/lib/shColour.ts`.

## 1. The reference screen is the iPhone

iPhones (since the iPhone 7) and iPads have factory-calibrated Display P3 screens.
StitchHaven treats them as the reference: if a colour on screen doesn't match the real
thread, the fix goes into the data (calibration, below), not into per-device tweaks.

Viewing conditions matter and can't be detected, so the calibration screen shows the
tips: True Tone and Night Shift off, brightness about 70 %, daylight (or 5000–6500 K
light), thread held next to the screen.

## 2. Master values: CIELAB (D65)

Every thread in the catalogue (`thread_catalogue`) has a master colour in CIELAB with a
D65 white. D65 is the white of both sRGB and Display P3, so no chromatic adaptation is
needed anywhere.

Starting values: stitchx's DMC (525) and Anchor (704) lists, ISC licence. stitchx stores
sRGB screen colours (its October 2026 calibration of the community table, darker and
richer than the usual copies). `scripts/import_stitchx_threads.py` converts them to Lab
and writes `backend/app/data/threads/*.csv`; `source.json` records the stitchx commit.
The catalogue is loaded at startup; new master values never touch calibration.

These are screen approximations, not official manufacturer colours (DMC and Anchor
publish none). A later option is measuring a real colour card with a colorimeter.

## 3. Calibration ("match to my card")

**Threads → Colours** shows every DMC colour. Tap one to open it full screen and use
**Lighter/Darker**, **Warmer/Cooler** and **More/Less vivid** until it matches the real
thread, then **It matches: save**.

- The controls work in Lab (`nudge` in both `colour.py` and `shColour.ts`): lighter
  changes L by 1.5; warmer moves b by 1.5 and a by 0.45; vivid scales the chroma by 5 %
  per step, keeping the hue.
- The correction is saved as Lab (`cal_l`, `cal_a`, `cal_b`) with the date and who
  checked. The master value is kept, so **Back to original** always works.
- Every change is mirrored to a readable file, `calibration/threads.csv` in the data
  folder (one row per corrected colour: brand, code, name, original Lab, corrected Lab,
  checked date, by whom, notes), and a line is added to `calibration/CHANGELOG.md`.
  **Download corrections** gets the CSV. The data folder is in every backup.
- The colour card shows how many colours are checked and can list only the unchecked
  ones.

**Where corrections apply:** everywhere a thread colour is shown. The server replaces
the chart's own colour with the calibrated one in every palette it sends (chart, key,
stats, the tracker), and the Threads screens use the catalogue. Charts keep their own
colour (from the PDF, OXS or the designer) for threads that aren't calibrated.

## 4. Drawing

- On screens that support it (`(color-gamut: p3)` and CSS `color(display-p3 …)`), the
  chart canvas is created with `colorSpace: "display-p3"` and calibrated threads are
  drawn with their P3 value. Swatches in Threads use P3 too. Other screens get sRGB.
- Each catalogue row also stores its P3 components (`p3`, "r g b" 0..1) derived from Lab.
- Out-of-gamut values are clipped per channel.
- Colour-critical drawing stays on 2D canvas (Safari has had wide-colour WebGL bugs).

## 5. Matching

Colour differences use CIEDE2000 (checked against Sharma, Wu and Dalal's published test
data), always on the calibrated values. The brand converter (Threads → Convert) uses the
conversion tables first (stitchx's reconciled DMC ↔ Anchor table, labelled official,
reconciled or single-source) and shows ΔE for each: under 2 "very close", under 5
"close", otherwise "noticeably different". With no table entry it offers the nearest
colour by ΔE.

## 6. Later phases

- Photo import (phase 0.6/0.9): read the embedded ICC profile (iPhone photos are
  Display P3) with Pillow ImageCms; untagged images are sRGB; never treat P3 as sRGB.
- PDFs (phase 0.7) embed a colour profile; printed colour is only a guide.
- Fabric colours (Create mode) use the same Lab storage and calibration screen.

## 7. Skein estimates (Threads → Shopping)

A full cross on 14-count with 2 strands uses about 1 inch of single strand (stitchx's
planning benchmark: an 8 m skein covers about 1,575 crosses with a 20 % allowance). It
scales with stitch size (fabric count, over two) and strands. Half stitches count as
0.5, quarters 0.25. Skeins: DMC and Anchor 8 m, Madeira 10 m, of 6 strands. The waste
allowance (Settings, default 20 %) is added once.

The shopping list adds up what every chart **still needs** (unstitched squares) per
thread, takes away the skeins in your stash, and rounds up: to buy = whole skeins of
(needed − owned). Backstitch and blends' second thread aren't counted yet.
