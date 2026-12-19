# ADR 0006: Suite look and chart gestures (phase 0.2)

- Status: accepted
- Date: 2026-12-19
- Decided by: Claude (autonomous run), within the approved design (addendum §1)

## Context

Addendum §1 describes the approved design: four sections, a Continue card, a
key strip and five tools on iPhone, "one finger marks, two fingers move",
highlight = dim + amber outline, marked stitches filled with the thread
colour, Daylight and Evening themes, a walkthrough and help. It also says
"match PlanHaven/ReelHaven's Mantine setup".

The inherited CrossStitchHelper front end has its own small CSS design system
(`index.css`, CSS variables read by the canvas renderer), about 50 e2e tests
written against it, and upstream fixes we want to keep merging.

## Decision

1. **No Mantine for now.** The design tokens (colours, radii, fonts) go into
   a new `frontend/src/stitchhaven.css`, loaded after `index.css`, overriding
   its variables. Rewriting every screen in Mantine would touch every
   inherited file and every e2e test, and break upstream merges, for no
   change the owner would see. Revisit if screens are rebuilt anyway.
2. **Fonts bundled, not fetched:** Inter and Space Grotesk from `@fontsource`
   (SIL OFL 1.1), Latin subset. No Google Fonts request (self-hosting rule,
   CSP `font-src 'self'`).
3. **Gestures on touch screens:** a one-finger tap toggles a stitch; a
   one-finger drag marks every full stitch it crosses (the drag writes the
   opposite of the first cell's state, as one undo step); two fingers pan and
   zoom together. Protection against accidental marks while pinching:
   - a drag only starts marking after 100 ms and 7 px of travel;
   - if a second finger lands during a drag, that drag's marks are undone;
   - a cancelled touch or a quick flick never counts as a tap.
   With a mouse, dragging still moves the chart (no second finger on a
   mouse). Half, quarter, backstitch and knot layers keep tap-to-mark only.
4. **Lock** makes the chart read-only (taps and drags never mark; moving and
   zooming still work). **Undo** moved to the header, always visible.
5. **Highlight:** the other colours fade (as before) and the chosen colour's
   areas get an amber (`#F5B63C`) outline along their edges, drawn on top,
   so DMC 310 stays visible on the dark Evening chart.
6. **Marked stitches** are filled with the thread colour; unmarked ones show a
   pale tint with the symbol. Settings → Chart offers the inherited look
   ("Fade with a cross") and a switch for symbols on marked stitches. Stored
   per device in localStorage (display preference, not data).
7. **Sections:** Stitch (home + library + tracker), Create and Threads
   (placeholders until phases 0.6 and 0.5), Stats. Settings is the last item
   of the sidebar on iPad/computer and a gear button at the top of each
   section on iPhone.
8. **iPhone tracker:** key strip + Mark, Park, Unpick, Highlight, More. Park
   and Unpick show a "coming in the next version" note until phase 0.4; More
   shows the full inherited toolbar (zoom, hide stitched, move, select,
   stitch type).

## Consequences

- Upstream CSS and screen fixes still merge; StitchHaven changes are marked
  `StitchHaven:` or live in `Sh*` components.
- Some upstream e2e tests needed small updates (Undo moved, iPhone tools behind
  More, the Colours button replaced by Highlight).
- To undo: remove the `stitchhaven.css` import in `main.tsx` (old look), set
  `markStyle` default to "classic" in `lib/chartPrefs.ts`, and remove the
  touch branch in `TrackScreen.onPointerMove`.
