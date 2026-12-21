# 0027: Create mode — subject finder and background removal

- Status: accepted
- Date: 2026-12-21

## Context
Phase 0.10 asks for a subject finder and better background removal in Create. The
owner's snowy swans picture came out faded: the swans cover about 8 % of the photo,
so the big pale sky decided the colours. "Leave a plain background unstitched" only
worked when the picture's border was one flat colour, so a garden or a room behind the
subject was always stitched.

We tried four small cut-out models on the CPU on the owner's 7 pictures: U²-Net,
U²-Net small (`u2netp`), rembg's reduced U²-Net (`silueta`) and IS-Net. U²-Net and
silueta gave the same masks (swans, squirrel, portraits, man and dog all clean);
`u2netp` lost parts of the man; IS-Net dropped the portrait's shirt and most of the
poster. U²-Net took 0.5–1.2 s a picture. silueta's weights have no stated licence;
U²-Net's are Apache 2.0 from its authors.

## Decision
- Create uses **U²-Net** (`u2net.onnx`, 176 MB, Apache 2.0) through onnxruntime on
  the CPU, in `app/create/subject.py`. Like the face model (ADR 0025) it is never in
  git: the Docker build and CI download it with a fixed checksum. No AI provider or
  network call is needed when the app runs.
- The subject score per stitch makes subject stitches count up to twice as much when
  choosing colours (`SUBJECT_WEIGHT`). No subject map when the "subject" covers under
  2 % or over 95 % of the picture.
- **Leave the background unstitched** (renamed from "…a plain background…") keeps the
  stitches scoring 0.5 or more, after joining pieces under 6 stitches to their
  surroundings. Without the model it falls back to the old plain-border rule.
- **Crop to the subject** (a new crop shortcut, `GET /create/designs/{id}/subject`)
  draws the crop box around the subject with 8 % margin. It's the real fix for small
  subjects: the swans fill the chart and get their own shades.

## Consequences
- The image is 176 MB bigger; a picture takes about a second longer to make versions.
- Colour weighting alone changed little on the 7 pictures (the swans still got 11
  colours, the other six barely moved); cropping is what helps small subjects.
- Without the model file (local runs without `backend/models/`) everything works as
  before.
