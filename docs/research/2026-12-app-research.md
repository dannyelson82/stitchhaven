# App research, December 2026

Summary of what stitchers say about the main tracker and pattern-making apps, gathered
19 Dec 2026 from App Store and Google Play listings and reviews, stitcher blogs and
comparison articles. Sources are listed at the end. Paraphrased; check the sources for
exact wording.

## What stitchers love

- Highlighting one colour across the whole chart ("no more missed stitches"), less eye strain.
- Multi-page PDFs joined into one continuous chart.
- Black-and-white chart that fills with thread colour as you stitch.
- Watching % done rise; today's count; stitches left per colour.
- Finish-date estimate and stitches-per-day target for a chosen date (Markup R-XP).
- Parking support (thread + corner), cross-country highlighting, diagonal 10-lines; full-
  coverage stitchers say these made big projects possible (Markup R-XP, Saga).
- Drag to mark runs; long-press to fill a 10×10 block or page (Pattern Keeper, Evenweave).
- Unpick marks (Pattern Keeper).
- Last-stitch marker (Markup R-XP).
- Key always visible (Knit Companion footer, Evenweave iPad sidebar).
- Responsive developers, video tutorials, user groups.
- One-time price, offline use.

## What they complain about

- Accidental marking from switching between zoom and mark modes; two-finger gestures not
  working while marking (Markup R-XP).
- Learning curve, too many options, no manual, help videos without sound (Saga, Markup,
  WinStitch's dense interface).
- No automatic sync between devices; manual export/import or zip copying (Pattern Keeper,
  Markup R-XP).
- Daily stitch counts lost the next day; stitches after midnight split across two days.
- Import problems: wrong grid count on scans, keys read from random chart symbols, crashes
  during key setup, all colours entered by hand.
- No backstitch, French knots, fractional stitches or mixed strand counts (Pattern Keeper's
  top wishes; Markup R-XP reviews).
- Highlighting dark threads like DMC 310 barely visible on dark themes (fixed by Evenweave).
- Symbols disappearing once stitches are marked (Saga review).
- Crashes during upload, battery drain after updates (Markup R-XP).
- Subscriptions and price rises (Markup R-XP).
- Can't add several files to one project or stitch-along parts later; want a combined
  shopping list across patterns (Markup R-XP reviews).
- Pattern makers: no black-and-white printable chart (StitchSketch), new designs opening
  with an empty palette (StitchHub), confetti fixed one stitch at a time (PCStitch),
  browser-only storage losing work (FlossCross), no mobile-friendly editor (Stitch Fiddle).

## Feature feasibility for StitchHaven

Easy: sync, multi-file import, highlight/multi-isolate/search, drag/erase marking, display
options after marking, chart dark mode, grid/guide options, rotate/mirror, stats, share
image, calculators, brand converter, Apple Pencil, trace-over image, display modes, simple
default mode + guide, starter palette.
Medium: join pages (planned), parking + auto-jump, restricted areas + minimap, beads and
specialty stitches, offline (needs HTTPS), layers, backstitch/fractional/knot tracking from
OXS and own designs.
Hard: backstitch/fractionals read from PDFs, photo/scan chart import (engine D), very large
charts (1000 × 1000) in a phone browser (target 500 × 500 first).
Skip: competitions/marathons, bundled designer charts, closed formats beyond stitchx.

## Pattern Keeper compatibility (from Pattern Keeper's own help pages)

Symbols as selectable TrueType text; Letter/A4 portrait; under 100 stitches per page,
ideally ~60; no grid preview page; standard key header names; full crosses only tracked.

## AI models

No open model is trained to make cross-stitch charts. Closest: Pixelization (SIGGRAPH Asia
2022, research use only), Deep Unsupervised Pixelization (2018), proper-pixel-art (palette
clean-up). Commercial generators use general image models then convert.

## Progress export in other apps

Pattern Keeper: export/import progress file (undocumented). Markup R-XP: zip transfer,
backup/restore (undocumented). Saga: progress to iCloud/Files (undocumented). StitchHub:
HUBS progress, HUBW PDF + calibration + progress, backup files. Evenweave: one-file backup.

## Sources

- Pattern Keeper: patternkeeper.app (home, FAQ, help, WinStitch/MacStitch and PCStitch
  export guides); thestitcherycorner.com/pattern-keeper-app-review;
  xstitch-patterns.net/blog/pattern-keeper-guide; notoriousneedle.com/pattern-keeper-
  alternative-ios-devices; thestitchersmuse.com/blogs/news/pattern-keeper-app-review;
  koolerdesign.com Pattern Keeper notes.
- Markup R-XP: App Store listing and reviews (id1559524491, several regions); Google Play
  listing reviews; patchworktimes.com/2024/02/06/markup-rxp; appshunter.io review summary.
- Cross Stitch Saga: App Store listing and reviews (id1440279996).
- StitchHub: App Store listing (id1638915175).
- Evenweave: App Store listing (id6791623062).
- mobistitch, StitchSketch, Stitchly, Cross Stitch Markup: App Store listings.
- Comparisons: lordlibidan.com (markup apps, pattern software, best apps);
  stitchmate.app/guides/cross-stitch-pattern-software-compared (vendor-written);
  cross.stitch-maker.com/en/guides/pattern-keeper; stitchmate.app guides on PDF quality.
- Colour: webkit.org blogs on Display P3 in CSS and canvas; DisplayMate and DXOMARK display
  tests (via GSMArena, Display Daily, DXOMARK).
- AI: github.com/WuZongWei6/Pixelization; Deep Unsupervised Pixelization (ACM TOG 2018);
  pypi.org/project/proper-pixel-art; stitchedup.uk.
- DMC colour data: github.com/sharlagelfand/dmc (MIT), originally from
  github.com/adrianj/CrossStitchCreator.
