# 0023: The symbol gallery for photo imports

- Status: accepted
- Date: 2026-12-20
- Extends: [0015](0015-engine-d-photos-and-scans.md), [0022](0022-reading-the-key-in-photos.md)
- Implements: SPEC §5.3 step 8 (cluster gallery with merge and split)

## Context
Engine D sorts a photo's squares into groups, one palette row per symbol or colour. It
sometimes takes two lookalike symbols (or two close shades) for one group, or splits
one symbol into two groups when the photo's light changes across the page. The import
wizard showed only one picture per row, so neither mistake could be seen or fixed
except by painting squares one area at a time.

## Decision
- When engine D reads a picture, the straightened, evenly lit picture
  (`engine-d.jpg`) and its grid corners (`engine-d-corners.npy`) are saved in the import
  job's folder. Nothing else is stored, and the folder goes with the job as before.
- `GET /api/imports/{id}/groups` lists each palette row with how many squares it has
  and a strip of up to 8 sample squares cut from the saved picture. It works from the
  job's current `detected_cells`, so it stays right after any change.
- `POST /api/imports/{id}/groups/merge` (`source`, `into`): the source row's squares
  join the other row and the source row is removed. Later rows move up one, and painted
  areas follow. The row that stays keeps its thread number. It takes the removed
  row's number only if it had none.
- `POST /api/imports/{id}/groups/{index}/split`: the row's squares are divided in two
  (two-means, started from the two most different squares so the answer is always the
  same). The split is by colour when the halves are clearly different colours
  (`COLOUR_JOIN`, colour read at the square's edge, and only hue in its middle, so a
  black ★ and a hollow ♡ don't count as colours). Otherwise it is by symbol shape. The
  smaller half gets a new row, with the next free symbol, no thread number and its own
  picture. On a colour chart it gets the colour measured on the photo.
- The gallery is a card on the Palette step, for photo and scan imports only (**Check
  the symbol groups**).

## Consequences
- A split only ever divides in two. A row that mixes three symbols needs two splits.
- Imports read before this change have no saved picture. Their gallery says so, and
  uploading the photo again makes it available.
- SPEC's "corrections table" (fixes kept when an import is re-run) is not built: a
  re-upload starts again from the picture.
- Undo: remove the gallery card from `ImportScreen.tsx`, the router from `app/main.py`
  and the `save_result` call in `imports.py`.
