# 0025: Create mode — faces, outlines and colour merging

- Status: accepted
- Date: 2026-12-21

## Context
The owner sent seven real pictures for Create mode (a poster, a cartoon, two paintings,
two portraits and a snowy photo), asking for the module to be finished and polished.
Run through phase 0.6's pipeline they showed:

- **Colours drifting.** A poster's navy background came out grey. Every small bright
  spot was protected, protected colours could never be dropped, so the big colours were
  dropped instead, and each merge moved stitches along a chain of close shades.
- **Faces losing their expression.** Eyes became one-stitch smudges of different sizes,
  or vanished; a rule-based skin finder could not tell a painted face from brickwork.
- **Cartoon outlines lost.** Ink lines thinner than a stitch disappear when the picture
  is shrunk.
- **Fix confetti doing nothing.** Snowflakes and fairy lights are single bright stitches
  kept on purpose, yet counted as confetti, so the button offered a fix it could not do.

The roadmap had face detection in phase 0.10 (Local AI), on the GPU.

## Decision
- **Colour merging** (`pipeline.merge_colours`): when a colour is dropped, each of its
  stitches goes to the nearest remaining colour *for that stitch's own colour*, so there
  is no drift along chains. Protected stitches weigh 8× when choosing which colour to
  drop, but no colour is immune. Small bright spots add at most 3 palette colours.
  Small patches within ΔE 8 of the colour around them join it (the addendum's ΔE 8
  neighbour rule; `Preset.blend_patch`).
- **Faces now, on the CPU** (`app/create/faces.py`): OpenCV Zoo's YuNet face detector
  (MIT licence, 230 kB ONNX, run by the OpenCV already bundled; well under a second a picture).
  This brings forward part of phase 0.10: it needs no GPU and no new package.
  - The model file is never in git. The Docker build fetches it with a checksum
    (`ADD --checksum`), and CI downloads and checks it the same way. Without the file
    there are no face rules, and everything else works.
  - Faces only steer the conversion; nothing is written as fact, so there is no `ai:`
    tag.
  - Inside a face, stitches count 3× when choosing colours, dark features (eyes,
    brows, mouth corners) are protected, and each eye gets a clean pupil of the darkest
    nearby thread: 1 stitch, or 2 × 2 with a highlight on faces 30+ stitches wide. Both
    eyes of a face get the same size. Faces under 20 stitches wide are counted, and the
    screen suggests a bigger width.
- **Outlines** (`app/create/backstitch.py`, off by default, **Add outlines
  (backstitch)**): thin ink lines in the full-size picture are snapped to the nearest
  stitch edge. An edge is backstitched when ink runs along most of it (70%), it
  separates two clearly different colours in the chart (ΔE 15+), and it is part of a
  run of 3 or more edges. Ink inside one colour area (leaves, brickwork) is texture
  and left out. The thread is the darkest in the chart when near-black, otherwise DMC
  310. The lines go with the version into the chart made by **Start stitching**.
- **Quality report**: lone stitches that are protected (eye highlights, small bright
  spots) are counted as `kept_spots`, not `lone_stitches`, and the screen says so.

## Consequences
- On the owner's seven pictures, Classic is under 1% lone stitches on six. On the man
  and dog painting all 260 lone stitches (1.17%) are snowflakes and lights kept on
  purpose, and the report now shows them that way. Faces were found in all five
  pictures with people (nine on the poster), and none in the others. Measurements are
  in progress.md.
- Outlines are a rough first pass, as the addendum says. On drawings with thick
  outlines (a stitch wide or more) the outlines are stitched in full instead.
- The faded snowy-swans photo still loses the swans' shape. A subject finder (phase
  0.10) is the right fix.
- Not done: colour families and a skin family, fur direction, fractionals, blends.

## Undo
Delete `faces.py` and `backstitch.py` and their calls in `pipeline.convert` and
`api/create.py`, and remove the model download from the Dockerfile and CI.
