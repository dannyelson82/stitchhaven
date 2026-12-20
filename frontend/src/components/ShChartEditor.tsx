// StitchHaven (phase 0.7, ADR 0012): the chart editor. Pencil, fill, replace colour,
// half and quarter stitches, backstitch (join the dots), French knots, eraser,
// undo/redo and three ways to look at the chart. Saving keeps progress on every
// square that didn't change, and says first how many marked stitches would be lost.
import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";

import { useT } from "../i18n";
import type { TranslationKey } from "../i18n/fr";
import { fetchGrid, fetchPatternDetail, translateApiError } from "../lib/api";
import { base64ToBytes, decodeUint16Layer } from "../lib/codec";
import { fetchSymbols, saveChartEdit, type ChartEditResult, type ChartSymbol } from "../lib/shExports";
import { fetchThreads, type Thread } from "../lib/shThreads";
import { useTheme } from "../lib/theme";
import { drawGrid, onSymbolImageLoaded, readGridTheme, type GridView } from "../pattern/render";
import {
  addKnot,
  addLine,
  addThread,
  clearRegion,
  LAYER_KINDS,
  moveRegion,
  normaliseRegion,
  respectProtection,
  visibleChart,
  type LayerKind,
  type Region,
  eraseNear,
  floodFill,
  HALF_BACKWARD,
  HALF_FORWARD,
  removeThread,
  replaceColour,
  setFull,
  setHalf,
  setQuarter,
  setSymbol,
  snapHalf,
  toEditBody,
  type EditChart,
} from "../pattern/shEditor";
import { drawStitchedPreview } from "../pattern/shStitchedPreview";
import type { Pattern } from "../pattern/types";
import { BackIcon, MinusIcon, PlusIcon } from "./Icons";

type Tool =
  | "pencil"
  | "fill"
  | "replace"
  | "select"
  | "half"
  | "quarter"
  | "backstitch"
  | "knot"
  | "erase"
  | "protect"
  | "pan";
type Mode = "symbols" | "colour" | "stitched";

const TOOLS: { tool: Tool; label: TranslationKey }[] = [
  { tool: "pencil", label: "sh.editor.tool.pencil" },
  { tool: "fill", label: "sh.editor.tool.fill" },
  { tool: "replace", label: "sh.editor.tool.replace" },
  { tool: "select", label: "sh.editor.tool.select" },
  { tool: "half", label: "sh.editor.tool.half" },
  { tool: "quarter", label: "sh.editor.tool.quarter" },
  { tool: "backstitch", label: "sh.editor.tool.backstitch" },
  { tool: "knot", label: "sh.editor.tool.knot" },
  { tool: "erase", label: "sh.editor.tool.erase" },
  { tool: "protect", label: "sh.editor.tool.protect" },
  { tool: "pan", label: "sh.editor.tool.pan" },
];
const MODES: { mode: Mode; label: TranslationKey }[] = [
  { mode: "symbols", label: "sh.editor.mode.symbols" },
  { mode: "colour", label: "sh.editor.mode.colour" },
  { mode: "stitched", label: "sh.editor.mode.stitched" },
];
const MAX_UNDO = 60;
const MIN_CELL = 2;
const MAX_CELL = 64;
const REMEMBER_KEY = "stitchhaven.rememberSymbols";
// One StitchHaven symbol each; palette indices 1-255 (ADR 0013).
const MAX_THREADS = 255;
const LAYER_LABELS: Record<LayerKind, TranslationKey> = {
  full: "sh.editor.layer.full",
  part: "sh.editor.layer.part",
  backstitch: "sh.editor.layer.backstitch",
  knots: "sh.editor.layer.knots",
};

async function loadChart(patternId: string): Promise<EditChart> {
  const [detail, grid] = await Promise.all([fetchPatternDetail(patternId), fetchGrid(patternId)]);
  const cells = grid.width * grid.height;
  const layer = (encoded: string | null | undefined, size: number): Uint8Array =>
    encoded != null ? Uint8Array.from(decodeUint16Layer(base64ToBytes(encoded))) : new Uint8Array(size);
  return {
    width: grid.width,
    height: grid.height,
    palette: [...detail.palette]
      .sort((a, b) => a.index_in_grid - b.index_in_grid)
      .map((entry) => ({
        brand: entry.brand,
        code: entry.code,
        name: entry.name,
        rgb_hex: entry.rgb_hex,
        hex: entry.rgb_hex,
        symbol: entry.symbol_key,
        strands_full: entry.strands_full,
        strands_back: entry.strands_back,
      })),
    full: layer(grid.layer_full, cells),
    half: layer(grid.layer_half, cells),
    halfDir: grid.layer_half_dir != null ? base64ToBytes(grid.layer_half_dir) : new Uint8Array(cells),
    slots: layer(grid.layer_slots, cells * 4),
    backstitch: grid.backstitch.map((l) => ({ x1: l.x1, y1: l.y1, x2: l.x2, y2: l.y2, paletteIndex: l.palette_index })),
    knots: grid.french_knots.map((k) => ({ x: k.x, y: k.y, paletteIndex: k.palette_index })),
  };
}

function toPattern(chart: EditChart, id: string): Pattern {
  return {
    id,
    name: "",
    width: chart.width,
    height: chart.height,
    cells: chart.full,
    cellsHalf: chart.half,
    cellsQuarter: new Uint8Array(chart.width * chart.height),
    cellsHalfDir: chart.halfDir,
    cellsSlots: chart.slots,
    backstitch: chart.backstitch,
    frenchKnots: chart.knots,
    palette: chart.palette.map((t) => ({ code: t.code, name: t.name, hex: t.hex, symbol: t.symbol })),
  };
}

function counts(chart: EditChart): number[] {
  const out = new Array<number>(chart.palette.length + 1).fill(0);
  for (const v of chart.full) out[v]! += 1;
  for (const v of chart.half) out[v]! += 1;
  for (const v of chart.slots) out[v]! += 1;
  for (const l of chart.backstitch) out[l.paletteIndex]! += 1;
  for (const k of chart.knots) out[k.paletteIndex]! += 1;
  return out;
}

function toggle<T>(set: ReadonlySet<T>, item: T): ReadonlySet<T> {
  const next = new Set(set);
  if (next.has(item)) next.delete(item);
  else next.add(item);
  return next;
}

interface Props {
  patternId: string;
  wide: boolean;
  /** Called after a successful save, or with `false` when leaving without saving. */
  onClose: (saved: boolean) => void;
}

export function ShChartEditor({ patternId, wide, onClose }: Props) {
  const t = useT();
  const { resolved } = useTheme();
  const canvasRef = useRef<HTMLCanvasElement>(null);

  const [chart, setChart] = useState<EditChart | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [past, setPast] = useState<EditChart[]>([]);
  const [future, setFuture] = useState<EditChart[]>([]);
  const [savedChart, setSavedChart] = useState<EditChart | null>(null);
  const [tool, setTool] = useState<Tool>("pencil");
  const [halfDir, setHalfDir] = useState(HALF_FORWARD);
  const [active, setActive] = useState(1);
  const [mode, setMode] = useState<Mode>("symbols");
  const [view, setView] = useState<GridView>({ cell: 12, x0: 0, y0: 0 });
  const [lineStart, setLineStart] = useState<{ x: number; y: number } | null>(null);
  const [confirm, setConfirm] = useState<ChartEditResult | null>(null);
  const [leaving, setLeaving] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [catalogue, setCatalogue] = useState<Thread[] | null>(null);
  const [newCode, setNewCode] = useState("");
  const [pickerFor, setPickerFor] = useState<number | null>(null);
  // Session-only helpers (not saved with the chart; see ADR 0012).
  const [mask, setMask] = useState<Uint8Array | null>(null);
  const [protecting, setProtecting] = useState(true);
  const [hidden, setHidden] = useState<ReadonlySet<LayerKind>>(new Set());
  const [locked, setLocked] = useState<ReadonlySet<LayerKind>>(new Set());
  const [selection, setSelection] = useState<Region | null>(null);
  const [moveBy, setMoveBy] = useState<{ dx: number; dy: number } | null>(null);
  const [trace, setTrace] = useState<{ image: HTMLImageElement; url: string; opacity: number } | null>(null);
  const maskRef = useRef(mask);
  maskRef.current = mask;
  const lockedRef = useRef(locked);
  lockedRef.current = locked;
  const selectFrom = useRef<{ x: number; y: number } | null>(null);
  const moveFrom = useRef<{ x: number; y: number } | null>(null);
  const guard = useCallback(
    (before: EditChart, after: EditChart) => respectProtection(before, after, maskRef.current, lockedRef.current),
    [],
  );
  useEffect(() => () => {
    if (trace !== null) URL.revokeObjectURL(trace.url);
  }, [trace]);
  const [symbolSet, setSymbolSet] = useState<ChartSymbol[] | null>(null);
  const [rememberSymbols, setRememberSymbols] = useState(() => localStorage.getItem(REMEMBER_KEY) === "1");

  const chartRef = useRef<EditChart | null>(null);
  chartRef.current = chart;
  const strokeBase = useRef<EditChart | null>(null);
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const pinch = useRef<{ distance: number; cell: number } | null>(null);
  const panFrom = useRef<{ x: number; y: number; x0: number; y0: number } | null>(null);

  useEffect(() => {
    let cancelled = false;
    loadChart(patternId)
      .then((loaded) => {
        if (cancelled) return;
        setChart(loaded);
        setSavedChart(loaded);
        const box = canvasRef.current?.getBoundingClientRect();
        const cell = box
          ? Math.max(MIN_CELL, Math.min(24, Math.floor(Math.min(box.width / loaded.width, box.height / loaded.height))))
          : 8;
        // Centre the whole chart in the canvas.
        const x0 = box ? -(box.width / cell - loaded.width) / 2 : 0;
        const y0 = box ? -(box.height / cell - loaded.height) / 2 : 0;
        setView({ cell, x0: Math.min(0, x0), y0: Math.min(0, y0) });
      })
      .catch((reason: unknown) => !cancelled && setLoadError(translateApiError(t, reason)));
    return () => {
      cancelled = true;
    };
  }, [patternId, t]);

  const dirty = chart !== null && chart !== savedChart;
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent): void => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  // What's drawn: hidden layers left out, and a selection being dragged shown in place.
  const shown = useMemo(() => {
    if (chart === null) return null;
    const moved = selection !== null && moveBy !== null ? guard(chart, moveRegion(chart, selection, moveBy.dx, moveBy.dy)) : chart;
    return visibleChart(moved, hidden);
  }, [chart, selection, moveBy, hidden, guard]);
  const pattern = useMemo(() => (shown ? toPattern(shown, patternId) : null), [shown, patternId]);
  const used = useMemo(() => (chart ? counts(chart) : []), [chart]);

  // Draw.
  const [symbolTick, setSymbolTick] = useState(0);
  useEffect(() => onSymbolImageLoaded(() => setSymbolTick((v) => v + 1)), []);
  useEffect(() => {
    const canvas = canvasRef.current;
    if (canvas === null || shown === null || pattern === null) return;
    const draw = (): void => {
      if (mode === "stitched") {
        drawStitchedPreview(canvas, shown, view, "#F4F1EA");
      } else {
        drawGrid(canvas, {
          pattern,
          done: mode === "colour" ? new Uint8Array(shown.full.length).fill(1) : null,
          view,
          theme: readGridTheme(canvas),
          highlight: 0,
          symbolsOnMarked: false,
        });
      }
      const g = canvas.getContext("2d");
      if (g === null) return;
      const accent = getComputedStyle(canvas).getPropertyValue("--color-accent").trim() || "#d97706";
      const sx = (x: number): number => (x - view.x0) * view.cell;
      const sy = (y: number): number => (y - view.y0) * view.cell;
      if (trace !== null) {
        g.globalAlpha = trace.opacity;
        g.drawImage(trace.image, sx(0), sy(0), shown.width * view.cell, shown.height * view.cell);
        g.globalAlpha = 1;
      }
      if (mask !== null) {
        // Protected squares: a diagonal hatch.
        g.strokeStyle = accent;
        g.lineWidth = 1;
        g.beginPath();
        const x0 = Math.max(0, Math.floor(view.x0));
        const y0 = Math.max(0, Math.floor(view.y0));
        const x1 = Math.min(shown.width, Math.ceil(view.x0 + canvas.clientWidth / view.cell));
        const y1 = Math.min(shown.height, Math.ceil(view.y0 + canvas.clientHeight / view.cell));
        for (let y = y0; y < y1; y++) {
          for (let x = x0; x < x1; x++) {
            if (mask[y * shown.width + x] !== 1) continue;
            g.moveTo(sx(x), sy(y + 1));
            g.lineTo(sx(x + 1), sy(y));
          }
        }
        g.stroke();
      }
      if (selection !== null) {
        const dx = moveBy?.dx ?? 0;
        const dy = moveBy?.dy ?? 0;
        g.strokeStyle = accent;
        g.lineWidth = 2;
        g.setLineDash([6, 4]);
        g.strokeRect(sx(selection.x0 + dx), sy(selection.y0 + dy), (selection.x1 - selection.x0) * view.cell, (selection.y1 - selection.y0) * view.cell);
        g.setLineDash([]);
      }
      if (lineStart !== null) {
        g.strokeStyle = accent;
        g.lineWidth = 2;
        g.beginPath();
        g.arc((lineStart.x - view.x0) * view.cell, (lineStart.y - view.y0) * view.cell, Math.max(5, view.cell * 0.3), 0, Math.PI * 2);
        g.stroke();
      }
    };
    draw();
    const observer = new ResizeObserver(draw);
    observer.observe(canvas);
    return () => observer.disconnect();
  }, [shown, pattern, view, mode, lineStart, resolved, symbolTick, trace, mask, selection, moveBy]);

  // History.
  const commit = useCallback((before: EditChart, after: EditChart) => {
    if (before === after) return;
    setPast((list) => [...list.slice(-(MAX_UNDO - 1)), before]);
    setFuture([]);
  }, []);
  const apply = useCallback(
    (change: (current: EditChart) => EditChart) => {
      const current = chartRef.current;
      if (current === null) return;
      const next = guard(current, change(current));
      if (next === current) return;
      commit(current, next);
      setChart(next);
    },
    [commit, guard],
  );
  const undo = useCallback(() => {
    setPast((list) => {
      const previous = list[list.length - 1];
      const current = chartRef.current;
      if (previous === undefined || current === null) return list;
      setFuture((f) => [current, ...f]);
      setChart(previous);
      return list.slice(0, -1);
    });
    setLineStart(null);
  }, []);
  const redo = useCallback(() => {
    setFuture((list) => {
      const next = list[0];
      const current = chartRef.current;
      if (next === undefined || current === null) return list;
      setPast((p) => [...p, current]);
      setChart(next);
      return list.slice(1);
    });
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent): void => {
      if (!(event.ctrlKey || event.metaKey) || (event.target as HTMLElement).tagName === "INPUT") return;
      const key = event.key.toLowerCase();
      if (key === "z" && !event.shiftKey) undo();
      else if (key === "y" || (key === "z" && event.shiftKey)) redo();
      else return;
      event.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [undo, redo]);

  // Zoom.
  const zoomAt = useCallback((nextCell: number, clientX: number, clientY: number) => {
    const canvas = canvasRef.current;
    if (canvas === null) return;
    const box = canvas.getBoundingClientRect();
    setView((v) => {
      const cell = Math.max(MIN_CELL, Math.min(MAX_CELL, nextCell));
      const gx = v.x0 + (clientX - box.left) / v.cell;
      const gy = v.y0 + (clientY - box.top) / v.cell;
      return { cell, x0: gx - (clientX - box.left) / cell, y0: gy - (clientY - box.top) / cell };
    });
  }, []);
  useEffect(() => {
    const canvas = canvasRef.current;
    if (canvas === null) return;
    const onWheel = (event: WheelEvent): void => {
      event.preventDefault();
      if (event.ctrlKey || Math.abs(event.deltaY) >= Math.abs(event.deltaX)) {
        zoomAt(view.cell * Math.pow(1.0015, -event.deltaY), event.clientX, event.clientY);
      } else {
        setView((v) => ({ ...v, x0: v.x0 + event.deltaX / v.cell }));
      }
    };
    canvas.addEventListener("wheel", onWheel, { passive: false });
    return () => canvas.removeEventListener("wheel", onWheel);
  }, [zoomAt, view.cell]);
  const zoomButton = (factor: number): void => {
    const box = canvasRef.current?.getBoundingClientRect();
    if (box) zoomAt(view.cell * factor, box.left + box.width / 2, box.top + box.height / 2);
  };

  // Pointer.
  const pointAt = (event: ReactPointerEvent<HTMLCanvasElement>): { gx: number; gy: number } => {
    const box = event.currentTarget.getBoundingClientRect();
    return { gx: view.x0 + (event.clientX - box.left) / view.cell, gy: view.y0 + (event.clientY - box.top) / view.cell };
  };

  const paintAt = (gx: number, gy: number, current: EditChart): EditChart => {
    const x = Math.floor(gx);
    const y = Math.floor(gy);
    switch (tool) {
      case "pencil":
        return setFull(current, x, y, active);
      case "half":
        return setHalf(current, x, y, active, halfDir);
      case "quarter":
        return setQuarter(current, gx, gy, active);
      case "erase": {
        const lines = eraseNear(current, gx, gy, Math.max(0.2, 8 / view.cell));
        return lines !== current ? lines : setFull(current, x, y, 0);
      }
      default:
        return current;
    }
  };

  const protectAt = (x: number, y: number): void => {
    if (chart === null || x < 0 || y < 0 || x >= chart.width || y >= chart.height) return;
    const i = y * chart.width + x;
    const value = protecting ? 1 : 0;
    setMask((current) => {
      if ((current?.[i] ?? 0) === value) return current;
      const next = current !== null ? current.slice() : new Uint8Array(chart.width * chart.height);
      next[i] = value;
      return next;
    });
  };

  const onPointerDown = (event: ReactPointerEvent<HTMLCanvasElement>): void => {
    if (chart === null) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    pointers.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pointers.current.size === 2) {
      // Second finger: pinch to zoom, and abandon the stroke the first finger began.
      const [a, b] = [...pointers.current.values()];
      pinch.current = { distance: Math.hypot(a!.x - b!.x, a!.y - b!.y), cell: view.cell };
      if (strokeBase.current !== null) setChart(strokeBase.current);
      strokeBase.current = null;
      panFrom.current = null;
      return;
    }
    if (tool === "pan" || event.button === 1) {
      panFrom.current = { x: event.clientX, y: event.clientY, x0: view.x0, y0: view.y0 };
      return;
    }
    const { gx, gy } = pointAt(event);
    const sqX = Math.floor(gx);
    const sqY = Math.floor(gy);
    if (tool === "select") {
      if (selection !== null && sqX >= selection.x0 && sqX < selection.x1 && sqY >= selection.y0 && sqY < selection.y1) {
        moveFrom.current = { x: sqX, y: sqY };
        setMoveBy({ dx: 0, dy: 0 });
      } else {
        selectFrom.current = { x: sqX, y: sqY };
        setSelection(normaliseRegion(sqX, sqY, sqX, sqY, chart));
      }
      return;
    }
    if (tool === "protect") {
      protectAt(sqX, sqY);
      selectFrom.current = { x: sqX, y: sqY };
      return;
    }
    if (active === 0 && tool !== "erase") return;
    switch (tool) {
      case "fill":
        apply((c) => floodFill(c, Math.floor(gx), Math.floor(gy), active));
        return;
      case "replace": {
        const i = Math.floor(gy) * chart.width + Math.floor(gx);
        const from = chart.full[i] || chart.half[i] || 0;
        if (from !== 0) apply((c) => replaceColour(c, from, active));
        return;
      }
      case "backstitch": {
        const point = { x: snapHalf(gx), y: snapHalf(gy) };
        if (point.x < 0 || point.y < 0 || point.x > chart.width || point.y > chart.height) return;
        if (lineStart === null) setLineStart(point);
        else if (lineStart.x === point.x && lineStart.y === point.y) setLineStart(null);
        else {
          apply((c) => addLine(c, { x1: lineStart.x, y1: lineStart.y, x2: point.x, y2: point.y, paletteIndex: active }));
          setLineStart(point);
        }
        return;
      }
      case "knot": {
        const x = snapHalf(gx);
        const y = snapHalf(gy);
        if (x >= 0 && y >= 0 && x <= chart.width && y <= chart.height) apply((c) => addKnot(c, { x, y, paletteIndex: active }));
        return;
      }
      default:
        strokeBase.current = chart;
        setChart(guard(chart, paintAt(gx, gy, chart)));
    }
  };

  const onPointerMove = (event: ReactPointerEvent<HTMLCanvasElement>): void => {
    if (!pointers.current.has(event.pointerId)) return;
    pointers.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pinch.current !== null && pointers.current.size === 2) {
      const [a, b] = [...pointers.current.values()];
      const distance = Math.hypot(a!.x - b!.x, a!.y - b!.y);
      zoomAt((pinch.current.cell * distance) / pinch.current.distance, (a!.x + b!.x) / 2, (a!.y + b!.y) / 2);
      return;
    }
    if (panFrom.current !== null) {
      const from = panFrom.current;
      setView((v) => ({ ...v, x0: from.x0 - (event.clientX - from.x) / v.cell, y0: from.y0 - (event.clientY - from.y) / v.cell }));
      return;
    }
    const current = chartRef.current;
    const { gx, gy } = pointAt(event);
    const sqX = Math.floor(gx);
    const sqY = Math.floor(gy);
    if (tool === "select" && current !== null) {
      if (moveFrom.current !== null) setMoveBy({ dx: sqX - moveFrom.current.x, dy: sqY - moveFrom.current.y });
      else if (selectFrom.current !== null) setSelection(normaliseRegion(selectFrom.current.x, selectFrom.current.y, sqX, sqY, current));
      return;
    }
    if (tool === "protect") {
      if (selectFrom.current !== null) protectAt(sqX, sqY);
      return;
    }
    if (strokeBase.current !== null && current !== null) {
      const next = guard(current, paintAt(gx, gy, current));
      if (next !== current) setChart(next);
    }
  };

  const onPointerUp = (event: ReactPointerEvent<HTMLCanvasElement>): void => {
    pointers.current.delete(event.pointerId);
    if (pointers.current.size < 2) pinch.current = null;
    panFrom.current = null;
    selectFrom.current = null;
    if (moveFrom.current !== null && selection !== null && moveBy !== null) {
      const { dx, dy } = moveBy;
      apply((c) => moveRegion(c, selection, dx, dy));
      setSelection({ x0: selection.x0 + dx, y0: selection.y0 + dy, x1: selection.x1 + dx, y1: selection.y1 + dy });
    }
    moveFrom.current = null;
    setMoveBy(null);
    const base = strokeBase.current;
    const current = chartRef.current;
    if (base !== null && current !== null) commit(base, current);
    strokeBase.current = null;
  };

  // Key.
  const loadCatalogue = (): void => {
    if (catalogue === null) void fetchThreads("DMC").then(setCatalogue).catch(() => setCatalogue([]));
  };
  const addFromCatalogue = (): void => {
    const code = newCode.trim().toUpperCase();
    const thread = catalogue?.find((th) => th.code.toUpperCase() === code);
    if (chart === null) return;
    if (thread === undefined) {
      setError(t("sh.editor.threadUnknown", { code: newCode.trim() }));
      return;
    }
    if (chart.palette.length >= MAX_THREADS) {
      setError(t("sh.editor.tooManyThreads"));
      return;
    }
    // "?" until saved: the server picks a free StitchHaven symbol unless one is chosen here.
    const symbol = "?";
    apply((c) =>
      addThread(c, { brand: thread.brand, code: thread.code, name: thread.name, rgb_hex: thread.original_hex, hex: thread.hex, symbol }),
    );
    setActive(chart.palette.length + 1);
    setNewCode("");
    setError(null);
  };

  // Save.
  const save = async (confirmed: boolean): Promise<void> => {
    if (chart === null) return;
    setBusy(true);
    setError(null);
    try {
      if (!confirmed) {
        const preview = await saveChartEdit(patternId, toEditBody(chart, true));
        if (preview.progress_lost > 0 || preview.symbol_clashes.length > 0) {
          setConfirm(preview);
          return;
        }
      }
      await saveChartEdit(patternId, toEditBody(chart, false, rememberSymbols));
      setSavedChart(chart);
      setConfirm(null);
      onClose(true);
    } catch (reason) {
      setError(translateApiError(t, reason));
    } finally {
      setBusy(false);
    }
  };

  if (loadError !== null) {
    return (
      <div className="screen">
        <p role="alert" className="tag tag-accent">{loadError}</p>
        <button type="button" className="btn btn-secondary" onClick={() => onClose(false)}>
          {t("sh.editor.back")}
        </button>
      </div>
    );
  }

  const activeThread = chart?.palette[active - 1];

  return (
    <div className={`sh-editor${wide ? " sh-editor-wide" : ""}`}>
      <div className="sh-editor-bar">
        <button
          type="button"
          className="btn btn-secondary sh-editor-icon"
          aria-label={t("sh.editor.back")}
          onClick={() => (dirty ? setLeaving(true) : onClose(false))}
        >
          <BackIcon size={18} />
        </button>
        <h2 className="sh-editor-title">{t("sh.editor.title")}</h2>
        <button type="button" className="btn btn-secondary" onClick={undo} disabled={past.length === 0}>
          {t("sh.editor.undo")}
        </button>
        <button type="button" className="btn btn-secondary" onClick={redo} disabled={future.length === 0}>
          {t("sh.editor.redo")}
        </button>
        <button type="button" className="btn btn-primary" disabled={!dirty || busy} onClick={() => void save(false)}>
          {t("sh.editor.save")}
        </button>
      </div>

      <div className="sh-editor-tools" role="toolbar" aria-label={t("sh.editor.tools")}>
        {TOOLS.map(({ tool: id, label }) => (
          <button
            key={id}
            type="button"
            className="sh-chip"
            aria-pressed={tool === id}
            onClick={() => {
              setTool(id);
              setLineStart(null);
            }}
          >
            {t(label)}
          </button>
        ))}
        {tool === "half" && (
          <span className="sh-editor-sub">
            <button type="button" className="sh-chip" aria-pressed={halfDir === HALF_FORWARD} aria-label={t("sh.editor.halfForward")} onClick={() => setHalfDir(HALF_FORWARD)}>
              /
            </button>
            <button type="button" className="sh-chip" aria-pressed={halfDir === HALF_BACKWARD} aria-label={t("sh.editor.halfBackward")} onClick={() => setHalfDir(HALF_BACKWARD)}>
              \
            </button>
          </span>
        )}
        {tool === "select" && selection !== null && (
          <span className="sh-editor-sub">
            <button type="button" className="sh-chip" onClick={() => apply((c) => clearRegion(c, selection))}>
              {t("sh.editor.clearSelection")}
            </button>
            <button type="button" className="sh-chip" onClick={() => setSelection(null)}>
              {t("sh.editor.deselect")}
            </button>
          </span>
        )}
        {tool === "protect" && (
          <span className="sh-editor-sub">
            <button type="button" className="sh-chip" aria-pressed={protecting} onClick={() => setProtecting(true)}>
              {t("sh.editor.protectOn")}
            </button>
            <button type="button" className="sh-chip" aria-pressed={!protecting} onClick={() => setProtecting(false)}>
              {t("sh.editor.protectOff")}
            </button>
            <button type="button" className="sh-chip" disabled={mask === null} onClick={() => setMask(null)}>
              {t("sh.editor.protectClear")}
            </button>
          </span>
        )}
        {lineStart !== null && (
          <button type="button" className="sh-chip" onClick={() => setLineStart(null)}>
            {t("sh.editor.endLine")}
          </button>
        )}
      </div>

      <div className="sh-editor-body">
        <div className="sh-editor-canvas-wrap">
          <canvas
            ref={canvasRef}
            className="sh-editor-canvas"
            data-tool={tool}
            aria-label={t("sh.editor.canvas")}
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
            onPointerCancel={onPointerUp}
          />
          <div className="sh-editor-view">
            {MODES.map(({ mode: id, label }) => (
              <button key={id} type="button" className="sh-chip" aria-pressed={mode === id} onClick={() => setMode(id)}>
                {t(label)}
              </button>
            ))}
            {trace === null ? (
              <label className="sh-chip">
                {t("sh.editor.trace")}
                <input
                  type="file"
                  accept="image/*"
                  hidden
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    event.target.value = "";
                    if (file === undefined) return;
                    // Stays on this device: the picture is never uploaded.
                    const url = URL.createObjectURL(file);
                    const image = new Image();
                    image.onload = () => setTrace({ image, url, opacity: 0.4 });
                    image.src = url;
                  }}
                />
              </label>
            ) : (
              <span className="sh-editor-sub">
                <label className="sh-editor-trace">
                  {t("sh.editor.traceOpacity")}
                  <input
                    type="range"
                    min={0.1}
                    max={0.9}
                    step={0.05}
                    value={trace.opacity}
                    onChange={(event) => setTrace({ ...trace, opacity: Number(event.target.value) })}
                  />
                </label>
                <button type="button" className="sh-chip" onClick={() => setTrace(null)}>
                  {t("sh.editor.traceRemove")}
                </button>
              </span>
            )}
            <button type="button" className="sh-chip" aria-label={t("track.zoomOut")} onClick={() => zoomButton(1 / 1.4)}>
              <MinusIcon size={16} />
            </button>
            <button type="button" className="sh-chip" aria-label={t("track.zoomIn")} onClick={() => zoomButton(1.4)}>
              <PlusIcon size={16} />
            </button>
          </div>
          <p className="sh-editor-hint text-muted">{t(`sh.editor.hint.${tool}` as TranslationKey)}</p>
        </div>

        <aside className="sh-editor-key" aria-label={t("sh.editor.key")}>
          <ul>
            {chart?.palette.map((thread, i) => (
              <li key={`${thread.brand}-${thread.code}-${thread.blend_code ?? ""}`}>
                <button
                  type="button"
                  className="sh-editor-swatch"
                  style={{ background: thread.hex }}
                  aria-label={t("sh.editor.changeSymbol", { thread: `${thread.brand} ${thread.code}` })}
                  onClick={() => {
                    setPickerFor(i + 1);
                    if (symbolSet === null) void fetchSymbols().then(setSymbolSet).catch(() => setSymbolSet([]));
                  }}
                >
                  {thread.symbol}
                </button>
                <button
                  type="button"
                  className="sh-editor-thread"
                  aria-pressed={active === i + 1}
                  onClick={() => setActive(i + 1)}
                >
                  <span>
                    {thread.brand} {thread.code}
                    <small className="text-muted"> {thread.name}</small>
                  </span>
                  <small className="text-muted num">{used[i + 1] ?? 0}</small>
                </button>
                {(used[i + 1] ?? 0) === 0 && (
                  <button
                    type="button"
                    className="sh-chip"
                    onClick={() => {
                      apply((c) => removeThread(c, i + 1));
                      setActive(1);
                    }}
                  >
                    {t("sh.editor.removeThread")}
                  </button>
                )}
              </li>
            ))}
          </ul>
          <form
            className="sh-editor-add"
            onSubmit={(event) => {
              event.preventDefault();
              addFromCatalogue();
            }}
          >
            <label>
              {t("sh.editor.addThread")}
              <input
                value={newCode}
                list="sh-editor-dmc"
                inputMode="text"
                placeholder="310"
                onFocus={loadCatalogue}
                onChange={(event) => setNewCode(event.target.value)}
              />
            </label>
            <datalist id="sh-editor-dmc">
              {catalogue?.map((th) => (
                <option key={th.code} value={th.code}>
                  {th.name}
                </option>
              ))}
            </datalist>
            <button type="submit" className="btn btn-secondary" disabled={newCode.trim() === "" || catalogue === null}>
              {t("sh.editor.add")}
            </button>
          </form>
          <fieldset className="sh-editor-layers">
            <legend>{t("sh.editor.layers")}</legend>
            {LAYER_KINDS.map((kind) => (
              <div key={kind}>
                <span>{t(LAYER_LABELS[kind])}</span>
                <label>
                  <input
                    type="checkbox"
                    checked={!hidden.has(kind)}
                    onChange={() => setHidden(toggle(hidden, kind))}
                  />
                  {t("sh.editor.layerShow")}
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={locked.has(kind)}
                    onChange={() => setLocked(toggle(locked, kind))}
                  />
                  {t("sh.editor.layerLock")}
                </label>
              </div>
            ))}
          </fieldset>
          <label className="sh-editor-remember">
            <input
              type="checkbox"
              checked={rememberSymbols}
              onChange={(event) => {
                setRememberSymbols(event.target.checked);
                localStorage.setItem(REMEMBER_KEY, event.target.checked ? "1" : "0");
              }}
            />
            {t("sh.editor.rememberSymbols")}
          </label>
          {activeThread !== undefined && (
            <p className="text-muted" style={{ fontSize: 12, margin: 0 }}>
              {t("sh.editor.active", { thread: `${activeThread.brand} ${activeThread.code}` })}
            </p>
          )}
        </aside>
      </div>

      {error !== null && (
        <p role="alert" className="tag tag-accent sh-editor-error">
          {error}
        </p>
      )}

      {pickerFor !== null && chart !== null && (
        <div className="sh-editor-dialog" role="dialog" aria-modal="true" aria-label={t("sh.editor.pickSymbol")}>
          <div className="sh-editor-dialog-card">
            <p>
              {t("sh.editor.pickSymbolFor", {
                thread: `${chart.palette[pickerFor - 1]?.brand ?? ""} ${chart.palette[pickerFor - 1]?.code ?? ""}`,
              })}
            </p>
            <div className="sh-symbol-grid">
              {symbolSet === null ? (
                <span className="text-muted">…</span>
              ) : (
                symbolSet.map((symbol) => {
                  const taken = chart.palette.some((th, i) => i !== pickerFor - 1 && th.symbol === symbol.char);
                  return (
                    <button
                      key={symbol.char}
                      type="button"
                      disabled={taken}
                      aria-pressed={chart.palette[pickerFor - 1]?.symbol === symbol.char}
                      onClick={() => {
                        apply((c) => setSymbol(c, pickerFor, symbol.char));
                        setPickerFor(null);
                      }}
                    >
                      {symbol.char}
                    </button>
                  );
                })
              )}
            </div>
            <button type="button" className="btn btn-secondary btn-block" onClick={() => setPickerFor(null)}>
              {t("sh.editor.close")}
            </button>
          </div>
        </div>
      )}

      {(confirm !== null || leaving) && (
        <div className="sh-editor-dialog" role="dialog" aria-modal="true">
          <div className="sh-editor-dialog-card">
            {confirm !== null ? (
              <>
                <p>{t("sh.editor.confirmChanged", { count: confirm.changed_squares })}</p>
                {confirm.progress_lost > 0 && (
                  <p>
                    <strong>{t("sh.editor.confirmLost", { count: confirm.progress_lost })}</strong>
                  </p>
                )}
                {confirm.symbol_clashes.length > 0 && (
                  <p>
                    {t("sh.editor.symbolClash", {
                      pairs: confirm.symbol_clashes.map(([a, b]) => `${a} & ${b}`).join(", "),
                    })}
                  </p>
                )}
                <button type="button" className="btn btn-primary btn-block" disabled={busy} onClick={() => void save(true)}>
                  {t("sh.editor.confirmSave")}
                </button>
                <button type="button" className="btn btn-secondary btn-block" disabled={busy} onClick={() => setConfirm(null)}>
                  {t("sh.editor.keepEditing")}
                </button>
              </>
            ) : (
              <>
                <p>{t("sh.editor.leaveQuestion")}</p>
                <button type="button" className="btn btn-primary btn-block" onClick={() => onClose(false)}>
                  {t("sh.editor.leave")}
                </button>
                <button type="button" className="btn btn-secondary btn-block" onClick={() => setLeaving(false)}>
                  {t("sh.editor.keepEditing")}
                </button>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
