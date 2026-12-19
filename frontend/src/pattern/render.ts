/**
 * Grid rendering on `<canvas>`.
 *
 * Non-negotiable project constraint: **never one DOM element per cell**. A
 * reference pattern has 45,900 cells; only the actually visible cells are
 * drawn, which makes a frame's cost proportional to the screen size rather
 * than the pattern size.
 */

import type { Pattern, Progress, SpecialProgress } from "./types";
import { cssColour, supportsP3 } from "../lib/shColour";

/** Below this cell size, symbols become unreadable. */
export const SYMBOL_MIN_CELL = 15;
/** Below this size, the grid lines swallow the pattern. */
export const GRIDLINE_MIN_CELL = 7;
/** Zoom bounds, in CSS pixels per cell. */
export const MIN_CELL = 4;
export const MAX_CELL = 34;

/**
 * Overscroll margin allowed beyond a pattern edge, in cells — so an edge cell
 * can be checked/painted without it staying stuck to the edge of the screen,
 * and more generally so the view never locks exactly on the grid's outline.
 * Proportional to the dimension (10%) rather than a fixed number of cells: a
 * small pattern painted by hand (Lot 2) and a 255-cell-wide grid need very
 * different absolute margins to feel comparable — a floor prevents a tiny
 * pattern from having almost no overscroll.
 */
export function panMargin(dimension: number): number {
  return Math.max(6, dimension * 0.1);
}

export interface GridTheme {
  /** Fabric colour, behind unstitched cells. */
  fabric: string;
  /** Application background colour, used to wash out done cells. */
  ground: string;
  /** Ink colour, used for strokes and symbols. */
  ink: string;
}

/** Visible portion of the grid. `x0`/`y0` can be fractional. */
export interface GridView {
  cell: number;
  x0: number;
  y0: number;
}

/**
 * Cache of the real symbols cut out of a PDF (Lot 4, `symbolSvg`), decoded
 * only once then reused for every cell and every render — never reloaded
 * from the SVG string on each frame. Module-level rather than per component:
 * several canvases (Tracking, import brush) often show the same palette, no
 * point decoding the same image twice.
 */
const symbolImageCache = new Map<string, HTMLImageElement>();
const symbolImagePending = new Set<string>();
const symbolImageListeners = new Set<() => void>();

/**
 * Subscribes to a real symbol finishing loading — a component calling
 * `drawGrid` must redraw when it fires, to replace the text fallback
 * (`entry.symbol`) as soon as the image becomes available. Returns an
 * unsubscribe function, for a regular React `useEffect`.
 */
export function onSymbolImageLoaded(listener: () => void): () => void {
  symbolImageListeners.add(listener);
  return () => symbolImageListeners.delete(listener);
}

function getSymbolImage(svg: string): HTMLImageElement | null {
  const cached = symbolImageCache.get(svg);
  if (cached !== undefined) return cached;
  if (!symbolImagePending.has(svg)) {
    symbolImagePending.add(svg);
    const image = new Image();
    image.onload = () => {
      symbolImageCache.set(svg, image);
      symbolImagePending.delete(svg);
      for (const listener of symbolImageListeners) listener();
    };
    image.onerror = () => {
      // Silent fallback to `entry.symbol` — a malformed SVG must never make
      // the cell disappear or break the rendering of the rest.
      symbolImagePending.delete(svg);
    };
    image.src = `data:image/svg+xml;base64,${btoa(svg)}`;
  }
  return null;
}

export interface DrawGridOptions {
  pattern: Pattern;
  done: Progress | null;
  /**
   * Progress of the four special stitch categories (Lot 8) — absent
   * (`null`/`undefined`) for a context that does not track them (import
   * brush): each category is then shown as entirely unchecked, never an
   * error or a missing cell.
   */
  special?: SpecialProgress | null;
  view: GridView;
  theme: GridTheme;
  /** 1-based palette index to highlight; 0 to highlight none. */
  highlight: number;
  gridlines?: boolean;
  /** StitchHaven (phase 0.4): colour of the every-10 lines (default: theme). */
  majorLineColour?: string;
  /** StitchHaven (phase 0.4): centre lines, optionally with the two diagonals. */
  guides?: "none" | "centre" | "centreDiagonal";
  /** StitchHaven (phase 0.4): only this box can be marked; outside is dimmed. */
  workArea?: { x0: number; y0: number; x1: number; y1: number } | null;
  /** Hides already stitched cells (bare fabric) rather than washing them out. */
  hideDone?: boolean;
  /**
   * StitchHaven (phase 0.2, addendum §1 rule 3): "fill" (default) shows
   * unstitched cells as a pale tint with their symbol and fills marked cells
   * with the full thread colour; "classic" is the inherited look (solid
   * colour, washed out with an X once marked).
   */
  markStyle?: "fill" | "classic";
  /** With "fill": keep symbols visible on marked cells (default true). */
  symbolsOnMarked?: boolean;
  /** Amber ring around highlighted stitches (rule 2), CSS colour. */
  highlightRing?: string;
  /**
   * Indices of cells (same indices as `pattern.cells`) flagged uncertain by
   * type B/C automatic detection (Lot 5, `uncertain_cells`) — doubtful colour
   * and/or ambiguous symbol. A visual marker in the import wizard
   * (`ImportGridPainter`) only, never used in Tracking.
   */
  uncertainCells?: ReadonlySet<number> | null;
  /** Colour of the uncertainty marker — read from `--color-accent` by the
   * caller, like `drawOverlay`, rather than derived from `theme`. */
  uncertainColor?: string;
}

/**
 * Reads the theme colours from the CSS variables.
 *
 * Avoids duplicating the theme palette in JavaScript: `index.css` remains the
 * single source of truth, and a theme change is enough to change rendering.
 */
export function readGridTheme(element: Element): GridTheme {
  const styles = getComputedStyle(element);
  const read = (name: string, fallback: string): string => {
    const value = styles.getPropertyValue(name).trim();
    return value === "" ? fallback : value;
  };
  return {
    fabric: read("--canvas-fabric", "#efe3cd"),
    ground: read("--canvas-ground", "#f5ead8"),
    ink: read("--canvas-ink", "#201e1d"),
  };
}

function parseHex(hex: string): [number, number, number] {
  const clean = hex.trim().replace("#", "");
  const full =
    clean.length === 3
      ? clean
          .split("")
          .map((c) => c + c)
          .join("")
      : clean;
  return [
    Number.parseInt(full.slice(0, 2), 16) || 0,
    Number.parseInt(full.slice(2, 4), 16) || 0,
    Number.parseInt(full.slice(4, 6), 16) || 0,
  ];
}

/** StitchHaven: black or white, whichever reads better on `hex`. */
export function contrastInk(hex: string): string {
  const [r, g, b] = parseHex(hex);
  const luminance = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
  return luminance > 0.55 ? "#1c2024" : "#ffffff";
}

/** Mixes two hexadecimal colours. `amount` goes from 0 (a) to 1 (b). */
export function mix(a: string, b: string, amount: number): string {
  const left = parseHex(a);
  const right = parseHex(b);
  const channel = (index: 0 | 1 | 2): string =>
    Math.round(left[index] + (right[index] - left[index]) * amount)
      .toString(16)
      .padStart(2, "0");
  return `#${channel(0)}${channel(1)}${channel(2)}`;
}

/**
 * Adjusts the canvas's internal resolution to the screen density.
 *
 * Without this, the grid is blurry on every Apple device. The ratio is capped
 * at 2: beyond that, the number of pixels to paint quadruples for an
 * invisible gain, and scrolling stutters on large patterns.
 */
function prepareCanvas(canvas: HTMLCanvasElement): {
  context: CanvasRenderingContext2D;
  width: number;
  height: number;
} | null {
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  if (width === 0 || height === 0) return null;

  const ratio = Math.min(window.devicePixelRatio || 1, 2);
  const pixelWidth = Math.round(width * ratio);
  const pixelHeight = Math.round(height * ratio);
  if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
    canvas.width = pixelWidth;
    canvas.height = pixelHeight;
  }

  // StitchHaven (phase 0.5): Display P3 canvas where the screen supports it.
  const context = canvas.getContext("2d", supportsP3() ? { colorSpace: "display-p3" } : undefined);
  if (context === null) return null;
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  return { context, width, height };
}

/**
 * 1/2 stitch (Lot 8): a triangle taking half of the cell, diagonal — a
 * single orientation (top-left corner) for lack of real direction
 * information in the data model (§6.3: one value per cell, not a stitch
 * direction), a simplification already settled in Lot 8.
 */
function fillHalfTriangle(
  g: CanvasRenderingContext2D,
  px: number,
  py: number,
  cell: number,
  fillStyle: string,
): void {
  g.fillStyle = fillStyle;
  g.beginPath();
  g.moveTo(px, py);
  g.lineTo(px + cell, py);
  g.lineTo(px, py + cell);
  g.closePath();
  g.fill();
}

/** StitchHaven: a half stitch drawn along its diagonal; 1 = "/", 2 = "\\". */
function fillHalfBand(
  g: CanvasRenderingContext2D,
  px: number,
  py: number,
  cell: number,
  fillStyle: string,
  direction: 1 | 2,
): void {
  const w = cell * 0.28;
  g.fillStyle = fillStyle;
  g.beginPath();
  if (direction === 1) {
    g.moveTo(px, py + cell - w);
    g.lineTo(px + cell - w, py);
    g.lineTo(px + cell, py);
    g.lineTo(px + cell, py + w);
    g.lineTo(px + w, py + cell);
    g.lineTo(px, py + cell);
  } else {
    g.moveTo(px, py);
    g.lineTo(px + w, py);
    g.lineTo(px + cell, py + cell - w);
    g.lineTo(px + cell, py + cell);
    g.lineTo(px + cell - w, py + cell);
    g.lineTo(px, py + w);
  }
  g.closePath();
  g.fill();
}

/** 1/4 stitch (Lot 8): a triangle smaller than a 1/2 stitch, same corner. */
function fillQuarterTriangle(
  g: CanvasRenderingContext2D,
  px: number,
  py: number,
  cell: number,
  fillStyle: string,
): void {
  g.fillStyle = fillStyle;
  g.beginPath();
  g.moveTo(px, py);
  g.lineTo(px + cell / 2, py);
  g.lineTo(px, py + cell / 2);
  g.closePath();
  g.fill();
}

/**
 * Markers of the cells flagged uncertain by automatic detection, each given
 * by the top-left corner `(px, py)` of a cell of `cell` pixels. Accent colour
 * with a halo in the canvas ground colour, so they stand out on any thread
 * colour — including the oranges and browns close to the accent itself.
 *
 * - Zoomed out (small cells): a square larger than the cell, centred on it —
 *   a cell of a pixel or two must still show where to look.
 * - Zoomed in: a ring around the cell plus a solid corner triangle, leaving
 *   the cell's colour and symbol readable.
 *
 * Two passes — every halo first, then every accent shape — so neighbouring
 * flagged cells merge into one solid shape with a single outline, rather than
 * each halo cutting through the marker next to it.
 */
export function drawUncertainMarkers(
  g: CanvasRenderingContext2D,
  positions: ReadonlyArray<readonly [number, number]>,
  cell: number,
  accent: string,
  halo: string,
  ink: string,
): void {
  g.save();
  if (cell < 10) {
    // Light halo inside a thin ink outline: stands out on the bare fabric of
    // an overview as well as on any thread colour.
    const size = Math.max(9, cell * 1.6);
    const offset = cell / 2 - size / 2;
    g.fillStyle = ink;
    for (const [px, py] of positions) g.fillRect(px + offset - 2.5, py + offset - 2.5, size + 5, size + 5);
    g.fillStyle = halo;
    for (const [px, py] of positions) g.fillRect(px + offset - 1.5, py + offset - 1.5, size + 3, size + 3);
    g.fillStyle = accent;
    for (const [px, py] of positions) g.fillRect(px + offset, py + offset, size, size);
    g.restore();
    return;
  }
  const line = Math.max(2, cell * 0.1);
  const inset = line / 2;
  const triangle = cell * 0.42;
  g.lineWidth = line + 2;
  g.strokeStyle = halo;
  for (const [px, py] of positions) g.strokeRect(px + inset, py + inset, cell - line, cell - line);
  g.lineWidth = line;
  g.strokeStyle = accent;
  g.fillStyle = accent;
  for (const [px, py] of positions) {
    g.strokeRect(px + inset, py + inset, cell - line, cell - line);
    g.beginPath();
    g.moveTo(px + cell - triangle, py);
    g.lineTo(px + cell, py);
    g.lineTo(px + cell, py + triangle);
    g.closePath();
    g.fill();
  }
  g.restore();
}

export function drawGrid(canvas: HTMLCanvasElement, options: DrawGridOptions): boolean {
  const prepared = prepareCanvas(canvas);
  if (prepared === null) return false;

  const { context: g, width: viewWidth, height: viewHeight } = prepared;
  const { pattern, done, view, theme, highlight, special = null } = options;
  const { cell, x0, y0 } = view;

  g.clearRect(0, 0, viewWidth, viewHeight);
  g.fillStyle = theme.fabric;
  g.fillRect(0, 0, viewWidth, viewHeight);

  const columns = Math.ceil(viewWidth / cell) + 1;
  const rows = Math.ceil(viewHeight / cell) + 1;
  const withSymbols = cell >= SYMBOL_MIN_CELL;

  if (withSymbols) {
    g.font = `${Math.round(cell * 0.62)}px ${getComputedStyle(canvas).fontFamily}`;
    g.textAlign = "center";
    g.textBaseline = "middle";
  }

  const firstColumn = Math.floor(x0);
  const firstRow = Math.floor(y0);

  for (let row = 0; row < rows; row++) {
    const y = firstRow + row;
    if (y < 0 || y >= pattern.height) continue;
    for (let column = 0; column < columns; column++) {
      const x = firstColumn + column;
      if (x < 0 || x >= pattern.width) continue;

      const index = y * pattern.width + x;
      const value = pattern.cells[index] ?? 0;
      const halfValue = pattern.cellsHalf[index] ?? 0;
      const quarterValue = pattern.cellsQuarter[index] ?? 0;
      // StitchHaven: quarter slots (TL, TR, BL, BR) — 3/4 and 1/4 stitches.
      const slots = pattern.cellsSlots;
      const hasSlots =
        slots !== undefined &&
        ((slots[index * 4] ?? 0) | (slots[index * 4 + 1] ?? 0) | (slots[index * 4 + 2] ?? 0) | (slots[index * 4 + 3] ?? 0)) !== 0;
      if (value === 0 && halfValue === 0 && quarterValue === 0 && !hasSlots) continue;

      const px = (x - x0) * cell;
      const py = (y - y0) * cell;

      if (value !== 0) {
        const entry = pattern.palette[value - 1];
        if (entry !== undefined) {
          const isDone = done !== null && done[index] === 1;
          // Hidden cell: leave it as bare fabric, exactly like an empty
          // pattern cell — this is what makes already stitched work visually
          // disappear rather than just washing it out.
          if (!(isDone && options.hideDone === true)) {
            const dimmed = highlight !== 0 && highlight !== value;

            if (options.markStyle !== "classic") {
              // StitchHaven "fill" look.
              g.globalAlpha = dimmed ? 0.14 : 1;
              g.fillStyle = isDone
                ? cssColour(entry.hex, entry.p3) // StitchHaven (phase 0.5)
                : mix(entry.hex, theme.fabric, withSymbols ? 0.72 : 0.45);
              g.fillRect(px, py, cell + 0.5, cell + 0.5);
              if (withSymbols && (!isDone || options.symbolsOnMarked !== false)) {
                const image = entry.symbolSvg !== undefined ? getSymbolImage(entry.symbolSvg) : null;
                if (image !== null) {
                  const size = cell * 0.7;
                  const inset = (cell - size) / 2;
                  g.drawImage(image, px + inset, py + inset, size, size);
                } else {
                  g.fillStyle = isDone ? contrastInk(entry.hex) : mix(entry.hex, theme.ink, 0.8);
                  g.fillText(entry.symbol, px + cell / 2, py + cell * 0.54);
                }
              }
              g.globalAlpha = 1;
            } else {
            g.globalAlpha = dimmed ? 0.14 : 1;
            // A done cell stays recognisable by its colour, but washed out:
            // that is what shows at a glance what is left to stitch.
            g.fillStyle = isDone ? mix(entry.hex, theme.ground, 0.62) : entry.hex;
            g.fillRect(px, py, cell + 0.5, cell + 0.5);

            if (isDone && cell >= 6) {
              g.strokeStyle = mix(entry.hex, theme.ink, 0.35);
              g.lineWidth = Math.max(1, cell * 0.11);
              g.beginPath();
              g.moveTo(px + cell * 0.22, py + cell * 0.22);
              g.lineTo(px + cell * 0.78, py + cell * 0.78);
              g.moveTo(px + cell * 0.78, py + cell * 0.22);
              g.lineTo(px + cell * 0.22, py + cell * 0.78);
              g.stroke();
            } else if (withSymbols) {
              const image = entry.symbolSvg !== undefined ? getSymbolImage(entry.symbolSvg) : null;
              if (image !== null) {
                const size = cell * 0.7;
                const inset = (cell - size) / 2;
                g.drawImage(image, px + inset, py + inset, size, size);
              } else {
                g.fillStyle = mix(entry.hex, theme.ink, 0.72);
                g.fillText(entry.symbol, px + cell / 2, py + cell * 0.54);
              }
            }
            g.globalAlpha = 1;
            }
          }
        }
      }

      // 1/2 and 1/4 stitches (Lot 8): layers independent of the full stitch
      // above, a cell can carry one, the other, both, or neither — see
      // `Pattern.cellsHalf`/`cellsQuarter`.
      if (halfValue !== 0) {
        const entry = pattern.palette[halfValue - 1];
        if (entry !== undefined) {
          const isDone = special !== null && special.half[index] === 1;
          if (!(isDone && options.hideDone === true)) {
            g.globalAlpha = highlight !== 0 && highlight !== halfValue ? 0.14 : 1;
            const fill = isDone ? mix(entry.hex, theme.ground, 0.62) : entry.hex;
            const direction = pattern.cellsHalfDir?.[index] ?? 0;
            if (direction === 1 || direction === 2) {
              // StitchHaven: a band along the real diagonal ("/" or "\").
              fillHalfBand(g, px, py, cell, fill, direction);
            } else {
              fillHalfTriangle(g, px, py, cell, fill);
            }
            g.globalAlpha = 1;
          }
        }
      }

      if (quarterValue !== 0) {
        const entry = pattern.palette[quarterValue - 1];
        if (entry !== undefined) {
          const isDone = special !== null && special.quarter[index] === 1;
          if (!(isDone && options.hideDone === true)) {
            g.globalAlpha = highlight !== 0 && highlight !== quarterValue ? 0.14 : 1;
            fillQuarterTriangle(
              g,
              px,
              py,
              cell,
              isDone ? mix(entry.hex, theme.ground, 0.62) : entry.hex,
            );
            g.globalAlpha = 1;
          }
        }
      }

      if (hasSlots && slots !== undefined) {
        const half = cell / 2;
        for (let slot = 0; slot < 4; slot++) {
          const slotValue = slots[index * 4 + slot] ?? 0;
          if (slotValue === 0) continue;
          const entry = pattern.palette[slotValue - 1];
          if (entry === undefined) continue;
          const isDone = special?.slot?.[index * 4 + slot] === 1;
          if (isDone && options.hideDone === true) continue;
          g.globalAlpha = highlight !== 0 && highlight !== slotValue ? 0.14 : 1;
          const fill =
            options.markStyle !== "classic"
              ? isDone
                ? entry.hex
                : mix(entry.hex, theme.fabric, 0.45)
              : isDone
                ? mix(entry.hex, theme.ground, 0.62)
                : entry.hex;
          g.fillStyle = fill;
          const sx = px + (slot === 1 || slot === 3 ? half : 0);
          const sy = py + (slot >= 2 ? half : 0);
          g.fillRect(sx, sy, half + 0.5, half + 0.5);
          g.globalAlpha = 1;
        }
      }
    }
  }

  // StitchHaven (phase 0.2, addendum §1 rule 2): outline the highlighted
  // colour with an amber ring along the edges of its areas. Dimming alone
  // fails for very dark threads such as DMC 310 on the Evening chart.
  if (highlight !== 0 && options.highlightRing !== undefined && cell >= 3) {
    g.strokeStyle = options.highlightRing;
    g.lineWidth = Math.max(1.5, Math.min(3, cell * 0.12));
    g.beginPath();
    const isHighlighted = (x: number, y: number): boolean =>
      x >= 0 && y >= 0 && x < pattern.width && y < pattern.height &&
      (pattern.cells[y * pattern.width + x] ?? 0) === highlight;
    for (let row = 0; row < rows; row++) {
      const y = firstRow + row;
      if (y < 0 || y >= pattern.height) continue;
      for (let column = 0; column < columns; column++) {
        const x = firstColumn + column;
        if (!isHighlighted(x, y)) continue;
        const px = (x - x0) * cell;
        const py = (y - y0) * cell;
        if (!isHighlighted(x, y - 1)) {
          g.moveTo(px, py);
          g.lineTo(px + cell, py);
        }
        if (!isHighlighted(x, y + 1)) {
          g.moveTo(px, py + cell);
          g.lineTo(px + cell, py + cell);
        }
        if (!isHighlighted(x - 1, y)) {
          g.moveTo(px, py);
          g.lineTo(px, py + cell);
        }
        if (!isHighlighted(x + 1, y)) {
          g.moveTo(px + cell, py);
          g.lineTo(px + cell, py + cell);
        }
      }
    }
    g.stroke();
  }

  // Backstitch and knots (Lot 8): rendered at every zoom level, unlike
  // symbols (`withSymbols`) — on a real paper diagram, these strokes stay
  // visible even on an overview of the grid, and a stitcher expects the same
  // here (direct feedback after real use). `lineWidth`/`radius` below have a
  // pixel floor (never proportional to `cell` alone) so they stay visible
  // even when zoomed far out. Checking a segment/knot remains reserved for
  // close zoom (`useTracker.ts`, same `SYMBOL_MIN_CELL` threshold): seeing it
  // does not imply being able to precisely target a cell a few pixels wide
  // with a finger. Linear scan of the whole list with coarse culling to the
  // view (as before): negligible even for a real pattern with several
  // hundred of them (Lot 9), see `pattern/specialHitTest.ts` for the same
  // limit on the interaction side.
  if (pattern.backstitch.length > 0) {
    const specialDone = special?.backstitch ?? null;
    g.lineCap = "round";
    for (let i = 0; i < pattern.backstitch.length; i++) {
      const segment = pattern.backstitch[i];
      if (segment === undefined) continue;
      const minX = Math.min(segment.x1, segment.x2);
      const maxX = Math.max(segment.x1, segment.x2);
      const minY = Math.min(segment.y1, segment.y2);
      const maxY = Math.max(segment.y1, segment.y2);
      if (maxX < firstColumn || minX > firstColumn + columns) continue;
      if (maxY < firstRow || minY > firstRow + rows) continue;

      const entry = pattern.palette[segment.paletteIndex - 1];
      if (entry === undefined) continue;
      const isDone = specialDone !== null && specialDone[i] === 1;
      if (isDone && options.hideDone === true) continue;

      // Dimmed under a colour filter like every other stitch category: only
      // the filtered colour can be checked (`useTracker.ts::toggleAtPoint`).
      g.globalAlpha = highlight !== 0 && highlight !== segment.paletteIndex ? 0.14 : 1;
      g.strokeStyle = isDone ? mix(entry.hex, theme.ground, 0.62) : mix(entry.hex, theme.ink, 0.2);
      g.lineWidth = Math.max(1.4, cell * 0.14);
      g.beginPath();
      g.moveTo((segment.x1 - x0) * cell, (segment.y1 - y0) * cell);
      g.lineTo((segment.x2 - x0) * cell, (segment.y2 - y0) * cell);
      g.stroke();
    }
    g.globalAlpha = 1;
  }

  if (pattern.frenchKnots.length > 0) {
    const specialDone = special?.knot ?? null;
    for (let i = 0; i < pattern.frenchKnots.length; i++) {
      const knot = pattern.frenchKnots[i];
      if (knot === undefined) continue;
      if (knot.x < firstColumn || knot.x > firstColumn + columns) continue;
      if (knot.y < firstRow || knot.y > firstRow + rows) continue;

      const entry = pattern.palette[knot.paletteIndex - 1];
      if (entry === undefined) continue;
      const isDone = specialDone !== null && specialDone[i] === 1;
      if (isDone && options.hideDone === true) continue;

      const px = (knot.x - x0) * cell;
      const py = (knot.y - y0) * cell;
      const radius = Math.max(1.6, cell * 0.24);
      g.globalAlpha = highlight !== 0 && highlight !== knot.paletteIndex ? 0.14 : 1;
      g.fillStyle = isDone ? mix(entry.hex, theme.ground, 0.62) : mix(entry.hex, theme.ink, 0.12);
      g.beginPath();
      g.arc(px, py, radius, 0, Math.PI * 2);
      g.fill();
    }
    g.globalAlpha = 1;
  }

  if (options.gridlines !== false && cell >= GRIDLINE_MIN_CELL) {
    g.strokeStyle = mix(theme.ground, theme.ink, 0.18);
    g.lineWidth = 1;
    g.beginPath();
    for (let x = firstColumn; x <= x0 + columns; x++) {
      const px = Math.round((x - x0) * cell) + 0.5;
      g.moveTo(px, 0);
      g.lineTo(px, viewHeight);
    }
    for (let y = firstRow; y <= y0 + rows; y++) {
      const py = Math.round((y - y0) * cell) + 0.5;
      g.moveTo(0, py);
      g.lineTo(viewWidth, py);
    }
    g.stroke();

    // Major lines every 10 cells: that is how stitches are counted on a
    // paper chart, and without them you get lost immediately.
    g.strokeStyle = options.majorLineColour ?? mix(theme.ground, theme.ink, 0.55);
    g.lineWidth = options.majorLineColour !== undefined ? 2 : 1.6;
    g.beginPath();
    for (let x = firstColumn; x <= x0 + columns; x++) {
      if (x % 10 !== 0) continue;
      const px = Math.round((x - x0) * cell) + 0.5;
      g.moveTo(px, 0);
      g.lineTo(px, viewHeight);
    }
    for (let y = firstRow; y <= y0 + rows; y++) {
      if (y % 10 !== 0) continue;
      const py = Math.round((y - y0) * cell) + 0.5;
      g.moveTo(0, py);
      g.lineTo(viewWidth, py);
    }
    g.stroke();
  }

  // StitchHaven (phase 0.4): work area (dim outside) and guides.
  const area = options.workArea;
  if (area != null) {
    const ax = (Math.min(area.x0, area.x1) - x0) * cell;
    const ay = (Math.min(area.y0, area.y1) - y0) * cell;
    const aw = (Math.abs(area.x1 - area.x0) + 1) * cell;
    const ah = (Math.abs(area.y1 - area.y0) + 1) * cell;
    g.fillStyle = theme.ground;
    g.globalAlpha = 0.6;
    g.fillRect(0, 0, viewWidth, Math.max(0, ay));
    g.fillRect(0, ay + ah, viewWidth, Math.max(0, viewHeight - ay - ah));
    g.fillRect(0, ay, Math.max(0, ax), ah);
    g.fillRect(ax + aw, ay, Math.max(0, viewWidth - ax - aw), ah);
    g.globalAlpha = 1;
    g.strokeStyle = theme.ink;
    g.lineWidth = 2;
    g.setLineDash([8, 5]);
    g.strokeRect(ax, ay, aw, ah);
    g.setLineDash([]);
  }
  if (options.guides !== undefined && options.guides !== "none") {
    const left = -x0 * cell;
    const top = -y0 * cell;
    const right = (pattern.width - x0) * cell;
    const bottom = (pattern.height - y0) * cell;
    const midX = (pattern.width / 2 - x0) * cell;
    const midY = (pattern.height / 2 - y0) * cell;
    g.strokeStyle = "#d63384";
    g.lineWidth = 2;
    g.setLineDash([10, 6]);
    g.beginPath();
    g.moveTo(midX, top);
    g.lineTo(midX, bottom);
    g.moveTo(left, midY);
    g.lineTo(right, midY);
    if (options.guides === "centreDiagonal") {
      g.moveTo(left, top);
      g.lineTo(right, bottom);
      g.moveTo(right, top);
      g.lineTo(left, bottom);
    }
    g.stroke();
    g.setLineDash([]);
  }

  // Uncertainty markers (import wizard only), drawn last — after every cell,
  // stitch and grid line — so a marker larger than its cell is never painted
  // over by the next cell, and grid lines never cut through it. They must be
  // findable at any zoom (issue #45): a marker drawn only from a few pixels
  // per cell, as before, simply did not exist on the overview of a large
  // grid — where the user starts.
  const uncertain = options.uncertainCells;
  if (uncertain !== null && uncertain !== undefined && uncertain.size > 0) {
    const positions: Array<[number, number]> = [];
    for (const index of uncertain) {
      const x = index % pattern.width;
      const y = (index - x) / pattern.width;
      if (x < firstColumn - 1 || x > firstColumn + columns || y < firstRow - 1 || y > firstRow + rows) {
        continue;
      }
      if (done !== null && done[index] === 1) continue;
      positions.push([(x - x0) * cell, (y - y0) * cell]);
    }
    drawUncertainMarkers(
      g,
      positions,
      cell,
      options.uncertainColor ?? theme.ink,
      theme.ground,
      theme.ink,
    );
  }

  return true;
}

export interface OverlayOptions {
  view: GridView;
  accent: string;
  cursor: { x: number; y: number } | null;
  selection: { x0: number; y0: number; x1: number; y1: number } | null;
  /** StitchHaven (phase 0.4): parked needles, drawn as a pin in their corner. */
  parking?: ReadonlyArray<{ row: number; col: number; corner: string; color: string }>;
  /** StitchHaven (phase 0.4): squares flagged "to unpick", drawn as a red cross. */
  unpick?: ReadonlyArray<{ row: number; col: number }>;
}

/** Position and selection markers, drawn on top of the grid. */
export function drawOverlay(canvas: HTMLCanvasElement, options: OverlayOptions): void {
  const g = canvas.getContext("2d");
  if (g === null) return;

  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  const { cell, x0, y0 } = options.view;

  if (options.cursor !== null) {
    const px = (options.cursor.x - x0) * cell;
    const py = (options.cursor.y - y0) * cell;
    g.strokeStyle = options.accent;
    g.lineWidth = 2;
    g.beginPath();
    g.moveTo(0, py + cell / 2);
    g.lineTo(width, py + cell / 2);
    g.moveTo(px + cell / 2, 0);
    g.lineTo(px + cell / 2, height);
    g.globalAlpha = 0.35;
    g.stroke();
    g.globalAlpha = 1;
    g.strokeRect(px - 1, py - 1, cell + 2, cell + 2);
  }

  // StitchHaven (phase 0.4).
  const flagColor = "#d6453d";
  for (const flag of options.unpick ?? []) {
    const px = (flag.col - x0) * cell;
    const py = (flag.row - y0) * cell;
    if (px < -cell || py < -cell || px > width || py > height) continue;
    const inset = Math.max(1, cell * 0.18);
    g.strokeStyle = flagColor;
    g.lineWidth = Math.max(1.5, cell * 0.12);
    g.beginPath();
    g.moveTo(px + inset, py + inset);
    g.lineTo(px + cell - inset, py + cell - inset);
    g.moveTo(px + cell - inset, py + inset);
    g.lineTo(px + inset, py + cell - inset);
    g.stroke();
  }
  for (const mark of options.parking ?? []) {
    const right = mark.corner === "tr" || mark.corner === "br";
    const bottom = mark.corner === "bl" || mark.corner === "br";
    const cx = (mark.col - x0 + (right ? 1 : 0)) * cell;
    const cy = (mark.row - y0 + (bottom ? 1 : 0)) * cell;
    if (cx < -20 || cy < -20 || cx > width + 20 || cy > height + 20) continue;
    const radius = Math.max(4, Math.min(10, cell * 0.32));
    g.beginPath();
    g.arc(cx, cy, radius, 0, Math.PI * 2);
    g.fillStyle = mark.color;
    g.fill();
    g.lineWidth = 2;
    g.strokeStyle = contrastInk(mark.color) === "#ffffff" ? "#ffffff" : "#1b1b1b";
    g.stroke();
  }

  const selection = options.selection;
  if (selection !== null) {
    const x = (Math.min(selection.x0, selection.x1) - x0) * cell;
    const y = (Math.min(selection.y0, selection.y1) - y0) * cell;
    const w = (Math.abs(selection.x1 - selection.x0) + 1) * cell;
    const h = (Math.abs(selection.y1 - selection.y0) + 1) * cell;
    g.fillStyle = options.accent;
    g.globalAlpha = 0.13;
    g.fillRect(x, y, w, h);
    g.globalAlpha = 1;
    g.strokeStyle = options.accent;
    g.lineWidth = 2;
    g.setLineDash([6, 4]);
    g.strokeRect(x, y, w, h);
    g.setLineDash([]);
  }
}

/** Thumbnail: the whole pattern fitted to the canvas, without symbols or grid lines. */
export function drawThumbnail(
  canvas: HTMLCanvasElement,
  pattern: Pattern,
  done: Progress | null,
  theme: GridTheme,
): boolean {
  const prepared = prepareCanvas(canvas);
  if (prepared === null) return false;

  const { context: g, width, height } = prepared;
  g.fillStyle = theme.fabric;
  g.fillRect(0, 0, width, height);

  const cell = Math.min(width / pattern.width, height / pattern.height);
  const offsetX = (width - cell * pattern.width) / 2;
  const offsetY = (height - cell * pattern.height) / 2;

  for (let y = 0; y < pattern.height; y++) {
    for (let x = 0; x < pattern.width; x++) {
      const index = y * pattern.width + x;
      const value = pattern.cells[index] ?? 0;
      if (value === 0) continue;
      const entry = pattern.palette[value - 1];
      if (entry === undefined) continue;
      g.fillStyle =
        done !== null && done[index] === 1
          ? mix(entry.hex, theme.ground, 0.45)
          : entry.hex;
      g.fillRect(offsetX + x * cell, offsetY + y * cell, cell + 0.6, cell + 0.6);
    }
  }
  return true;
}
