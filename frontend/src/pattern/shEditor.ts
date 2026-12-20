/**
 * StitchHaven (phase 0.7, ADR 0012): the chart editor's data and tools, as plain
 * functions. Every tool takes a chart and returns a new one (or the same object when
 * nothing changed), so undo and redo are just a list of earlier charts.
 */

import type { EditThread } from "../lib/shExports";

export interface EditLine {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  paletteIndex: number;
}

export interface EditKnot {
  x: number;
  y: number;
  paletteIndex: number;
}

export interface EditChart {
  width: number;
  height: number;
  /** The key; 1-based indices below point into it. `hex` is what the screen shows. */
  palette: ReadonlyArray<EditThread & { hex: string; symbol: string; symbolChosen?: string }>;
  full: Uint8Array;
  half: Uint8Array;
  /** 0 none, 1 "/", 2 "\\" (same as the server's `layer_half_dir`). */
  halfDir: Uint8Array;
  /** Quarter slots, 4 per square (TL, TR, BL, BR). */
  slots: Uint8Array;
  backstitch: readonly EditLine[];
  knots: readonly EditKnot[];
}

export const HALF_FORWARD = 1;
export const HALF_BACKWARD = 2;

function inside(chart: EditChart, x: number, y: number): boolean {
  return x >= 0 && y >= 0 && x < chart.width && y < chart.height;
}

/** Pencil: a full stitch (or 0 to clear the square). Clears any part stitch there. */
export function setFull(chart: EditChart, x: number, y: number, index: number): EditChart {
  if (!inside(chart, x, y)) return chart;
  const i = y * chart.width + x;
  const slotsUsed = chart.slots[i * 4]! | chart.slots[i * 4 + 1]! | chart.slots[i * 4 + 2]! | chart.slots[i * 4 + 3]!;
  if (chart.full[i] === index && chart.half[i] === 0 && slotsUsed === 0) return chart;
  const full = chart.full.slice();
  full[i] = index;
  let { half, halfDir, slots } = chart;
  if (half[i] !== 0) {
    half = half.slice();
    halfDir = halfDir.slice();
    half[i] = 0;
    halfDir[i] = 0;
  }
  if (slotsUsed !== 0) {
    slots = slots.slice();
    slots.fill(0, i * 4, i * 4 + 4);
  }
  return { ...chart, full, half, halfDir, slots };
}

/** Half stitch in one direction; replaces whatever was in the square. */
export function setHalf(chart: EditChart, x: number, y: number, index: number, dir: number): EditChart {
  if (!inside(chart, x, y)) return chart;
  const i = y * chart.width + x;
  if (chart.half[i] === index && chart.halfDir[i] === dir && chart.full[i] === 0) return chart;
  const cleared = setFull(chart, x, y, 0);
  const half = cleared.half.slice();
  const halfDir = cleared.halfDir.slice();
  half[i] = index;
  halfDir[i] = dir;
  return { ...cleared, half, halfDir };
}

/** Quarter stitch in the corner of the square nearest to (gx, gy). */
export function setQuarter(chart: EditChart, gx: number, gy: number, index: number): EditChart {
  const x = Math.floor(gx);
  const y = Math.floor(gy);
  if (!inside(chart, x, y)) return chart;
  const i = y * chart.width + x;
  const slot = (gy - y >= 0.5 ? 2 : 0) + (gx - x >= 0.5 ? 1 : 0);
  if (chart.slots[i * 4 + slot] === index && chart.full[i] === 0) return chart;
  const full = chart.full.slice();
  full[i] = 0;
  const slots = chart.slots.slice();
  slots[i * 4 + slot] = index;
  return { ...chart, full, slots };
}

/** Bucket fill: every square joined (sideways, not diagonally) to (x, y) with the same full stitch. */
export function floodFill(chart: EditChart, x: number, y: number, index: number): EditChart {
  if (!inside(chart, x, y)) return chart;
  const { width, height } = chart;
  const target = chart.full[y * width + x]!;
  if (target === index) return chart;
  const full = chart.full.slice();
  const stack = [y * width + x];
  while (stack.length > 0) {
    const i = stack.pop()!;
    if (full[i] !== target) continue;
    // Squares with a part stitch are a boundary when filling empty fabric.
    if (target === 0 && (chart.half[i] !== 0 || hasSlots(chart, i))) continue;
    full[i] = index;
    const cx = i % width;
    if (cx > 0) stack.push(i - 1);
    if (cx < width - 1) stack.push(i + 1);
    if (i >= width) stack.push(i - width);
    if (i < width * (height - 1)) stack.push(i + width);
  }
  return { ...chart, full };
}

function hasSlots(chart: EditChart, i: number): boolean {
  return (chart.slots[i * 4]! | chart.slots[i * 4 + 1]! | chart.slots[i * 4 + 2]! | chart.slots[i * 4 + 3]!) !== 0;
}

/** Every stitch of one thread becomes another (all stitch kinds). */
export function replaceColour(chart: EditChart, from: number, to: number): EditChart {
  if (from === to || from === 0) return chart;
  const swap = (layer: Uint8Array): Uint8Array => layer.map((v) => (v === from ? to : v));
  return {
    ...chart,
    full: swap(chart.full),
    half: swap(chart.half),
    halfDir: chart.half.some((v) => v === from) && to === 0 ? chart.halfDir.map((d, i) => (chart.half[i] === from ? 0 : d)) : chart.halfDir,
    slots: swap(chart.slots),
    backstitch: to === 0 ? chart.backstitch.filter((l) => l.paletteIndex !== from) : chart.backstitch.map((l) => (l.paletteIndex === from ? { ...l, paletteIndex: to } : l)),
    knots: to === 0 ? chart.knots.filter((k) => k.paletteIndex !== from) : chart.knots.map((k) => (k.paletteIndex === from ? { ...k, paletteIndex: to } : k)),
  };
}

/** Backstitch and knots sit on corners or square middles: round to the nearest half square. */
export const snapHalf = (value: number): number => Math.round(value * 2) / 2;

export function addLine(chart: EditChart, line: EditLine): EditChart {
  if (line.x1 === line.x2 && line.y1 === line.y2) return chart;
  const same = (l: EditLine): boolean =>
    l.paletteIndex === line.paletteIndex &&
    ((l.x1 === line.x1 && l.y1 === line.y1 && l.x2 === line.x2 && l.y2 === line.y2) ||
      (l.x1 === line.x2 && l.y1 === line.y2 && l.x2 === line.x1 && l.y2 === line.y1));
  if (chart.backstitch.some(same)) return chart;
  return { ...chart, backstitch: [...chart.backstitch, line] };
}

export function addKnot(chart: EditChart, knot: EditKnot): EditChart {
  const at = chart.knots.findIndex((k) => k.x === knot.x && k.y === knot.y);
  if (at >= 0 && chart.knots[at]!.paletteIndex === knot.paletteIndex) return chart;
  const knots = chart.knots.filter((_, i) => i !== at);
  return { ...chart, knots: [...knots, knot] };
}

function distanceToLine(px: number, py: number, l: EditLine): number {
  const dx = l.x2 - l.x1;
  const dy = l.y2 - l.y1;
  const t = Math.max(0, Math.min(1, ((px - l.x1) * dx + (py - l.y1) * dy) / (dx * dx + dy * dy || 1)));
  return Math.hypot(px - (l.x1 + t * dx), py - (l.y1 + t * dy));
}

/** Eraser for lines and knots: removes the nearest one within `reach` squares. */
export function eraseNear(chart: EditChart, gx: number, gy: number, reach = 0.35): EditChart {
  let best = reach;
  let kind: "line" | "knot" | null = null;
  let at = -1;
  chart.knots.forEach((k, i) => {
    const d = Math.hypot(gx - k.x, gy - k.y);
    if (d <= best) [best, kind, at] = [d, "knot", i];
  });
  chart.backstitch.forEach((l, i) => {
    const d = distanceToLine(gx, gy, l);
    if (d < best) [best, kind, at] = [d, "line", i];
  });
  if (kind === "knot") return { ...chart, knots: chart.knots.filter((_, i) => i !== at) };
  if (kind === "line") return { ...chart, backstitch: chart.backstitch.filter((_, i) => i !== at) };
  return chart;
}

/** How many stitches of each kind use thread `index` (1-based). */
export function usage(chart: EditChart, index: number): number {
  let n = 0;
  for (const v of chart.full) if (v === index) n++;
  for (const v of chart.half) if (v === index) n++;
  for (const v of chart.slots) if (v === index) n++;
  for (const l of chart.backstitch) if (l.paletteIndex === index) n++;
  for (const k of chart.knots) if (k.paletteIndex === index) n++;
  return n;
}

/** Takes an unused thread out of the key, renumbering the others. */
export function removeThread(chart: EditChart, index: number): EditChart {
  if (usage(chart, index) > 0) return chart;
  const shift = (v: number): number => (v > index ? v - 1 : v);
  const layer = (a: Uint8Array): Uint8Array => a.map(shift);
  return {
    ...chart,
    palette: chart.palette.filter((_, i) => i !== index - 1),
    full: layer(chart.full),
    half: layer(chart.half),
    slots: layer(chart.slots),
    backstitch: chart.backstitch.map((l) => ({ ...l, paletteIndex: shift(l.paletteIndex) })),
    knots: chart.knots.map((k) => ({ ...k, paletteIndex: shift(k.paletteIndex) })),
  };
}

export function addThread(chart: EditChart, thread: EditChart["palette"][number]): EditChart {
  if (chart.palette.some((t) => t.brand === thread.brand && t.code === thread.code && !t.blend_code)) return chart;
  return { ...chart, palette: [...chart.palette, thread] };
}

/** Gives thread `index` (1-based) a symbol picked by hand. */
export function setSymbol(chart: EditChart, index: number, symbol: string): EditChart {
  const thread = chart.palette[index - 1];
  if (thread === undefined || thread.symbol === symbol) return chart;
  if (chart.palette.some((t, i) => i !== index - 1 && t.symbol === symbol)) return chart;
  return {
    ...chart,
    palette: chart.palette.map((t, i) => (i === index - 1 ? { ...t, symbol, symbolChosen: symbol } : t)),
  };
}

/** The body for `PUT /patterns/{id}/chart`. */
export function toEditBody(chart: EditChart, dryRun: boolean, rememberSymbols = false) {
  const anyHalf = chart.half.some((v) => v !== 0);
  const anySlots = chart.slots.some((v) => v !== 0);
  return {
    palette: chart.palette.map(({ hex: _hex, symbol: _symbol, symbolChosen, ...thread }) => ({
      ...thread,
      symbol: symbolChosen ?? null,
    })),
    full: Array.from(chart.full),
    half: anyHalf ? Array.from(chart.half) : null,
    half_dir: anyHalf ? Array.from(chart.halfDir) : null,
    slots: anySlots ? Array.from(chart.slots) : null,
    backstitch: chart.backstitch.map((l) => ({ x1: l.x1, y1: l.y1, x2: l.x2, y2: l.y2, palette_index: l.paletteIndex })),
    knots: chart.knots.map((k) => ({ x: k.x, y: k.y, palette_index: k.paletteIndex })),
    dry_run: dryRun,
    remember_symbols: rememberSymbols,
  };
}

/** Number of squares that differ between two versions (for the "unsaved" badge). */
export function changedSquares(a: EditChart, b: EditChart): number {
  let n = 0;
  for (let i = 0; i < a.full.length; i++) {
    if (
      a.full[i] !== b.full[i] ||
      a.half[i] !== b.half[i] ||
      a.halfDir[i] !== b.halfDir[i] ||
      a.slots[i * 4] !== b.slots[i * 4] ||
      a.slots[i * 4 + 1] !== b.slots[i * 4 + 1] ||
      a.slots[i * 4 + 2] !== b.slots[i * 4 + 2] ||
      a.slots[i * 4 + 3] !== b.slots[i * 4 + 3]
    ) {
      n++;
    }
  }
  return n;
}

/** A box of squares, inclusive of x0/y0 and exclusive of x1/y1. */
export interface Region {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export function normaliseRegion(ax: number, ay: number, bx: number, by: number, chart: EditChart): Region {
  const clamp = (v: number, max: number): number => Math.max(0, Math.min(max, v));
  return {
    x0: clamp(Math.min(ax, bx), chart.width),
    y0: clamp(Math.min(ay, by), chart.height),
    x1: clamp(Math.max(ax, bx) + 1, chart.width),
    y1: clamp(Math.max(ay, by) + 1, chart.height),
  };
}

const lineInside = (l: EditLine, r: Region): boolean =>
  Math.min(l.x1, l.x2) >= r.x0 && Math.max(l.x1, l.x2) <= r.x1 && Math.min(l.y1, l.y2) >= r.y0 && Math.max(l.y1, l.y2) <= r.y1;
const knotInside = (k: EditKnot, r: Region): boolean => k.x >= r.x0 && k.x <= r.x1 && k.y >= r.y0 && k.y <= r.y1;

/** Empties every square in the box, with the lines and knots that sit wholly inside it. */
export function clearRegion(chart: EditChart, r: Region): EditChart {
  const full = chart.full.slice();
  const half = chart.half.slice();
  const halfDir = chart.halfDir.slice();
  const slots = chart.slots.slice();
  for (let y = r.y0; y < r.y1; y++) {
    for (let x = r.x0; x < r.x1; x++) {
      const i = y * chart.width + x;
      full[i] = 0;
      half[i] = 0;
      halfDir[i] = 0;
      slots.fill(0, i * 4, i * 4 + 4);
    }
  }
  return {
    ...chart,
    full,
    half,
    halfDir,
    slots,
    backstitch: chart.backstitch.filter((l) => !lineInside(l, r)),
    knots: chart.knots.filter((k) => !knotInside(k, r)),
  };
}

/** Moves the box's stitches by (dx, dy) squares; what lands outside the chart is dropped. */
export function moveRegion(chart: EditChart, r: Region, dx: number, dy: number): EditChart {
  if (dx === 0 && dy === 0) return chart;
  const { width, height } = chart;
  const cleared = clearRegion(chart, r);
  const full = cleared.full;
  const half = cleared.half;
  const halfDir = cleared.halfDir;
  const slots = cleared.slots;
  for (let y = r.y0; y < r.y1; y++) {
    for (let x = r.x0; x < r.x1; x++) {
      const tx = x + dx;
      const ty = y + dy;
      if (tx < 0 || ty < 0 || tx >= width || ty >= height) continue;
      const from = y * width + x;
      const to = ty * width + tx;
      full[to] = chart.full[from]!;
      half[to] = chart.half[from]!;
      halfDir[to] = chart.halfDir[from]!;
      for (let s = 0; s < 4; s++) slots[to * 4 + s] = chart.slots[from * 4 + s]!;
    }
  }
  const fits = (x: number, y: number): boolean => x >= 0 && y >= 0 && x <= width && y <= height;
  const lines = chart.backstitch
    .filter((l) => lineInside(l, r))
    .map((l) => ({ ...l, x1: l.x1 + dx, y1: l.y1 + dy, x2: l.x2 + dx, y2: l.y2 + dy }))
    .filter((l) => fits(l.x1, l.y1) && fits(l.x2, l.y2));
  const knots = chart.knots
    .filter((k) => knotInside(k, r))
    .map((k) => ({ ...k, x: k.x + dx, y: k.y + dy }))
    .filter((k) => fits(k.x, k.y));
  return { ...cleared, backstitch: [...cleared.backstitch, ...lines], knots: [...cleared.knots, ...knots] };
}

/** Stitch kinds the editor treats as layers (shown/hidden, locked). */
export type LayerKind = "full" | "part" | "backstitch" | "knots";
export const LAYER_KINDS: readonly LayerKind[] = ["full", "part", "backstitch", "knots"];

/**
 * Undoes whatever a tool did to protected squares and locked layers: `after` with
 * `before`'s values put back there. Returns `after` itself when nothing needed fixing.
 */
export function respectProtection(
  before: EditChart,
  after: EditChart,
  mask: Uint8Array | null,
  locked: ReadonlySet<LayerKind>,
): EditChart {
  if (before === after) return after;
  let result = after;
  if (locked.has("full") && after.full !== before.full) result = { ...result, full: before.full };
  if (locked.has("part") && (after.half !== before.half || after.slots !== before.slots)) {
    result = { ...result, half: before.half, halfDir: before.halfDir, slots: before.slots };
  }
  if (locked.has("backstitch") && after.backstitch !== before.backstitch) result = { ...result, backstitch: before.backstitch };
  if (locked.has("knots") && after.knots !== before.knots) result = { ...result, knots: before.knots };
  if (mask === null || !mask.includes(1)) return result;
  const layers = ["full", "half", "halfDir"] as const;
  let changed = false;
  const copies: Partial<Record<(typeof layers)[number] | "slots", Uint8Array>> = {};
  for (let i = 0; i < mask.length; i++) {
    if (mask[i] !== 1) continue;
    for (const name of layers) {
      if (result[name][i] !== before[name][i]) {
        copies[name] ??= result[name].slice();
        copies[name]![i] = before[name][i]!;
        changed = true;
      }
    }
    for (let s = 0; s < 4; s++) {
      if (result.slots[i * 4 + s] !== before.slots[i * 4 + s]) {
        copies.slots ??= result.slots.slice();
        copies.slots[i * 4 + s] = before.slots[i * 4 + s]!;
        changed = true;
      }
    }
  }
  return changed ? { ...result, ...copies } : result;
}

/** The chart as drawn, with hidden layers left out. */
export function visibleChart(chart: EditChart, hidden: ReadonlySet<LayerKind>): EditChart {
  if (hidden.size === 0) return chart;
  const empty = (a: Uint8Array): Uint8Array => new Uint8Array(a.length);
  return {
    ...chart,
    full: hidden.has("full") ? empty(chart.full) : chart.full,
    half: hidden.has("part") ? empty(chart.half) : chart.half,
    slots: hidden.has("part") ? empty(chart.slots) : chart.slots,
    backstitch: hidden.has("backstitch") ? [] : chart.backstitch,
    knots: hidden.has("knots") ? [] : chart.knots,
  };
}
