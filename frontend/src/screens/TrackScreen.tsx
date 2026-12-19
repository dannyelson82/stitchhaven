import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
  type ReactElement,
} from "react";

import { ColorList } from "../components/ColorList";
import {
  BackIcon,
  BackstitchIcon,
  CloseIcon,
  EyeOffIcon,
  FrenchKnotIcon,
  HalfStitchIcon,
  MinusIcon,
  PanIcon,
  PlusIcon,
  QuarterStitchIcon,
  SelectIcon,
  StitchIcon,
} from "../components/Icons";
import { useT } from "../i18n";
import type { TranslationKey } from "../i18n/fr";
import { useElementSize } from "../lib/hooks";
import { useNumberFormat } from "../lib/format";
import { useTheme } from "../lib/theme";
import { useChartPrefs } from "../lib/chartPrefs";
import {
  HighlightIcon,
  LockIcon,
  TimerIcon,
  MarkIcon,
  MoreIcon,
  ParkIcon,
  UndoArrowIcon,
  UnlockIcon,
  UnpickIcon,
} from "../components/ShIcons";
import {
  SYMBOL_MIN_CELL,
  contrastInk,
  drawGrid,
  drawOverlay,
  onSymbolImageLoaded,
  readGridTheme,
} from "../pattern/render";
import type { CellPosition, Tracker } from "../state/useTracker";
import { useComfortMarks } from "../state/useComfortMarks";
import { cssColour } from "../lib/shColour";
import { ShMinimap } from "../components/ShMinimap";
import { fetchProgress } from "../lib/api";
import {
  JUMP_TO_LAST_KEY,
  fetchTimer,
  startTimer,
  stopTimer,
  type Corner,
} from "../lib/shComfort";

/**
 * Distance, in pixels, beyond which a touch is considered a pan rather than a
 * tap.
 *
 * Too low, and checking a cell moves the grid by accident; too high, and
 * scrolling feels sticky. This value is tuned for a finger, not a mouse.
 */
const DRAG_THRESHOLD = 7;

/**
 * StitchHaven (phase 0.2, ADR 0006): a one-finger drag only starts marking
 * after this many milliseconds, so the first finger of a pinch (the second
 * usually lands within ~50 ms) never marks. If a second finger arrives later,
 * the marks of that drag are undone anyway.
 */
const STROKE_DELAY_MS = 100;

/** Cells on the straight line between two cells (Bresenham), both included. */
function cellsBetween(a: CellPosition, b: CellPosition): CellPosition[] {
  const cells: CellPosition[] = [];
  let x = a.x;
  let y = a.y;
  const dx = Math.abs(b.x - a.x);
  const dy = -Math.abs(b.y - a.y);
  const sx = a.x < b.x ? 1 : -1;
  const sy = a.y < b.y ? 1 : -1;
  let err = dx + dy;
  for (let guard = 0; guard < 10_000; guard++) {
    cells.push({ x, y });
    if (x === b.x && y === b.y) break;
    const e2 = 2 * err;
    if (e2 >= dy) {
      err += dy;
      x += sx;
    }
    if (e2 <= dx) {
      err += dx;
      y += sy;
    }
  }
  return cells;
}

interface TrackScreenProps {
  tracker: Tracker;
  wide: boolean;
  onBack: () => void;
}

/**
 * Key of the Tracking toolbars (issue #50): each icon with its name and what
 * it does — the toolbars show icons only, and a touch screen has no hover
 * tooltip to reveal their names. Same icons and names as the toolbars.
 */
/** StitchHaven (phase 0.4): hold this long without moving to fill a 10×10 block. */
const LONG_PRESS_MS = 550;

const TOOL_HELP: ReadonlyArray<{
  title: TranslationKey;
  items: ReadonlyArray<{
    Icon: (props: { size?: number }) => ReactElement;
    label: TranslationKey;
    description: TranslationKey;
  }>;
}> = [
  {
    // StitchHaven (phase 0.2): Undo and the lock live in the header.
    title: "sh.track.help.headerTitle",
    items: [
      { Icon: UndoArrowIcon, label: "track.undo", description: "track.help.undo" },
      { Icon: LockIcon, label: "sh.track.lock", description: "sh.track.help.lock" },
      { Icon: TimerIcon, label: "sh.track.timer", description: "sh.track.help.timer" },
    ],
  },
  {
    title: "track.help.toolsTitle",
    items: [
      { Icon: MinusIcon, label: "track.zoomOut", description: "track.help.zoomOut" },
      { Icon: PlusIcon, label: "track.zoomIn", description: "track.help.zoomIn" },
      { Icon: EyeOffIcon, label: "track.hideDone", description: "track.help.hideDone" },
      { Icon: StitchIcon, label: "track.tool.stitch", description: "track.help.stitch" },
      { Icon: PanIcon, label: "track.tool.pan", description: "track.help.pan" },
      { Icon: SelectIcon, label: "track.tool.select", description: "track.help.select" },
      // StitchHaven (phase 0.4).
      { Icon: ParkIcon, label: "sh.track.parkTool", description: "sh.track.help.park" },
      { Icon: UnpickIcon, label: "sh.track.unpickTool", description: "sh.track.help.unpick" },
    ],
  },
  {
    title: "track.help.layersTitle",
    items: [
      { Icon: StitchIcon, label: "track.layer.full", description: "track.help.full" },
      { Icon: HalfStitchIcon, label: "track.layer.half", description: "track.help.half" },
      { Icon: QuarterStitchIcon, label: "track.layer.quarter", description: "track.help.quarter" },
      { Icon: BackstitchIcon, label: "track.layer.backstitch", description: "track.help.backstitch" },
      { Icon: FrenchKnotIcon, label: "track.layer.knot", description: "track.help.knot" },
    ],
  },
];

export function TrackScreen({ tracker, wide, onBack }: TrackScreenProps) {
  const t = useT();
  const formatNumber = useNumberFormat();
  const { resolved } = useTheme();
  const [chartPrefs] = useChartPrefs();

  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [wrapRef, size] = useElementSize<HTMLDivElement>();
  const [drawerOpen, setDrawerOpen] = useState(false);
  /** Key of the toolbar icons (issue #50) — the icons alone carry no text. */
  const [helpOpen, setHelpOpen] = useState(false);
  // StitchHaven (phase 0.2): "More" shows the full toolbar on iPhone.
  const [moreOpen, setMoreOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const noticeTimer = useRef<number | undefined>(undefined);
  const showNotice = useCallback((text: string) => {
    setNotice(text);
    window.clearTimeout(noticeTimer.current);
    noticeTimer.current = window.setTimeout(() => setNotice(null), 2600);
  }, []);
  useEffect(() => () => window.clearTimeout(noticeTimer.current), []);
  // StitchHaven (phase 0.4): Park and Unpick modes; a tap then parks the
  // needle (corner nearest the tap) or flags/clears the square.
  const [comfortMode, setComfortMode] = useState<"park" | "unpick" | null>(null);
  const comfort = useComfortMarks(tracker.pattern.id);
  // StitchHaven (phase 0.4): once an Apple Pencil (or any pen) is used, the
  // pen marks and fingers only move the chart.
  const penSeenRef = useRef(false);
  const longPressTimer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(longPressTimer.current), []);

  const dragRef = useRef<{
    active: boolean;
    panning: boolean;
    startX: number;
    startY: number;
    lastX: number;
    lastY: number;
    cell: CellPosition | null;
    /** Fractional touch point (Lot 8), captured at the same moment as `cell`
     * — needed to target a backstitch segment or a knot, which are not aligned
     * on the cell grid (see `tracker.toggleAtPoint`). */
    point: { gx: number; gy: number } | null;
    /** StitchHaven: touch drag marking (null = not marking). */
    pointerType: string;
    startTime: number;
    stroke: { value: 0 | 1 | null; last: CellPosition } | null;
    /** StitchHaven (phase 0.4): a long-press filled a block; the release is not a tap. */
    longPressed?: boolean;
  }>({
    pointerType: "mouse",
    startTime: 0,
    stroke: null,
    active: false,
    panning: false,
    startX: 0,
    startY: 0,
    lastX: 0,
    lastY: 0,
    cell: null,
    point: null,
  });

  /** Last known position (client coordinates) of each active touch. */
  const pointersRef = useRef<Map<number, { x: number; y: number }>>(new Map());
  /**
   * Two-finger pinch state, active between the moment the second touch goes
   * down and the moment either of the two is released. `ids` fixes the two
   * pointers tracked for the whole gesture: any third touch is ignored rather
   * than disturbing the computation.
   */
  const pinchRef = useRef<{
    ids: [number, number];
    initialDistance: number;
    initialCell: number;
    /** StitchHaven: last midpoint, for two-finger panning. */
    lastMidX: number;
    lastMidY: number;
  } | null>(null);

  const {
    pattern,
    view,
    tool,
    activeLayer,
    highlight,
    hideDone,
    cursor,
    selection,
    totals,
    counts,
    version,
  } = tracker;

  // StitchHaven (phase 0.4): when the highlighted colour is finished, move
  // the highlight to the next colour that still has stitches left.
  const highlightRemaining = highlight === 0 ? null : (counts[highlight - 1]?.remaining ?? null);
  const previousRemaining = useRef<{ index: number; remaining: number | null }>({
    index: 0,
    remaining: null,
  });
  useEffect(() => {
    const previous = previousRemaining.current;
    previousRemaining.current = { index: highlight, remaining: highlightRemaining };
    if (
      highlight === 0 ||
      previous.index !== highlight ||
      previous.remaining === null ||
      previous.remaining === 0 ||
      highlightRemaining !== 0
    ) {
      return;
    }
    const next = counts.find((entry) => entry.index > highlight && entry.remaining > 0) ??
      counts.find((entry) => entry.remaining > 0);
    if (next === undefined) return;
    tracker.toggleHighlight(next.index);
    showNotice(
      t("sh.track.nextColour", { done: counts[highlight - 1]?.code ?? "", next: next.code }),
    );
  }, [highlight, highlightRemaining, counts, tracker, showNotice, t]);

  // StitchHaven (phase 0.4): keep the screen on while the chart is open.
  useEffect(() => {
    const wakeLock = (navigator as Navigator & {
      wakeLock?: { request: (type: "screen") => Promise<{ release: () => Promise<void> }> };
    }).wakeLock;
    if (wakeLock === undefined) return;
    let sentinel: { release: () => Promise<void> } | null = null;
    let live = true;
    const acquire = (): void => {
      if (document.visibilityState !== "visible") return;
      wakeLock
        .request("screen")
        .then((lock) => {
          if (live) sentinel = lock;
          else void lock.release();
        })
        .catch(() => undefined);
    };
    acquire();
    document.addEventListener("visibilitychange", acquire);
    return () => {
      live = false;
      document.removeEventListener("visibilitychange", acquire);
      void sentinel?.release().catch(() => undefined);
    };
  }, []);

  // StitchHaven (phase 0.4): stitching timer, shared by every device.
  const [timerStart, setTimerStart] = useState<number | null>(null);
  const [, setTimerTick] = useState(0);
  useEffect(() => {
    let live = true;
    fetchTimer(pattern.id)
      .then((rows) => {
        const running = rows.find((row) => row.ended_at === null);
        if (live) setTimerStart(running ? Date.parse(running.started_at) : null);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [pattern.id]);
  useEffect(() => {
    if (timerStart === null) return;
    const id = window.setInterval(() => setTimerTick((v) => v + 1), 15000);
    return () => window.clearInterval(id);
  }, [timerStart]);
  const toggleTimer = (): void => {
    if (timerStart === null) {
      setTimerStart(Date.now());
      void startTimer(pattern.id)
        .then((row) => setTimerStart(Date.parse(row.started_at)))
        .catch(() => {
          setTimerStart(null);
          showNotice(t("sh.track.offlineAction"));
        });
    } else {
      setTimerStart(null);
      void stopTimer(pattern.id)
        .then((row) =>
          showNotice(t("sh.track.timerSaved", { count: row.stitch_count, minutes: row.minutes })),
        )
        .catch(() => showNotice(t("sh.track.offlineAction")));
    }
  };
  const timerMinutes = timerStart === null ? 0 : Math.max(0, Math.floor((Date.now() - timerStart) / 60000));

  // StitchHaven (phase 0.4): the last stitch marked on any device.
  const [lastStitch, setLastStitch] = useState<{ row: number; col: number } | null>(null);
  useEffect(() => {
    let live = true;
    fetchProgress(pattern.id)
      .then((progress) => {
        if (live && progress.last_row != null && progress.last_col != null) {
          setLastStitch({ row: progress.last_row, col: progress.last_col });
        }
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [pattern.id]);

  // A real symbol (Lot 4) decodes asynchronously the first time it appears on
  // screen (see `onSymbolImageLoaded`): this counter forces a re-render once
  // it is ready, to replace the text fallback shown in the meantime.
  const [symbolImageTick, setSymbolImageTick] = useState(0);
  useEffect(() => onSymbolImageLoaded(() => setSymbolImageTick((value) => value + 1)), []);

  // Redraws the grid then the markers. The dependencies cover everything that
  // can change the image: progress, view, filter, theme and box size.
  useEffect(() => {
    const canvas = canvasRef.current;
    if (canvas === null) return;

    const theme = readGridTheme(canvas);
    const drawn = drawGrid(canvas, {
      pattern,
      done: tracker.done,
      special: tracker.special,
      view,
      theme,
      highlight,
      hideDone,
      // StitchHaven (phase 0.2).
      markStyle: chartPrefs.markStyle,
      symbolsOnMarked: chartPrefs.symbolsOnMarked,
      guides: chartPrefs.guides,
      ...(chartPrefs.majorLineColour !== "" && { majorLineColour: chartPrefs.majorLineColour }),
      workArea: tracker.workArea,
      highlightRing:
        getComputedStyle(canvas).getPropertyValue("--color-highlight-ring").trim() || "#f5b63c",
    });
    if (!drawn) return;

    const accent = getComputedStyle(canvas).getPropertyValue("--color-accent").trim();
    drawOverlay(canvas, {
      view,
      accent,
      cursor,
      selection,
      parking: comfort.parking.map((mark) => ({
        ...mark,
        color: pattern.palette[mark.palette_index - 1]?.hex ?? accent,
      })),
      unpick: comfort.unpick
        .filter((flag) => flag.layer === "full")
        .map((flag) => ({ row: Math.floor(flag.index / pattern.width), col: flag.index % pattern.width })),
    });
  }, [
    chartPrefs,
    pattern,
    tracker.done,
    tracker.special,
    version,
    view,
    highlight,
    hideDone,
    cursor,
    selection,
    comfort.parking,
    comfort.unpick,
    tracker.workArea,
    resolved,
    size,
    symbolImageTick,
  ]);

  // Wheel and trackpad (two-finger scroll, on macOS as on Windows): zooms
  // under the cursor rather than scrolling the page. A native DOM listener
  // rather than React `onWheel`: a React handler is attached as "passive" for
  // this event, which would stop `preventDefault()` from working and let the
  // page scroll behind the canvas.
  useEffect(() => {
    const canvas = canvasRef.current;
    if (canvas === null) return;

    const onWheel = (event: WheelEvent): void => {
      event.preventDefault();
      // Horizontal trackpad swipe (deltaX): pans the view rather than
      // zooming — an explicit request, distinct from vertical scrolling
      // (deltaY), which zooms. A diagonal gesture does a bit of both at once:
      // both must go through the same `zoomTo` call, which recomputes the
      // view's origin entirely — a separate `setOffset` for the pan would
      // immediately be overwritten (a real bug found in manual testing:
      // panning seemed stuck as soon as you zoomed at the same time).
      const panDeltaX = event.deltaX !== 0 ? event.deltaX / view.cell : 0;
      if (event.deltaY !== 0) {
        const rect = canvas.getBoundingClientRect();
        // Exponential scale for the zoom factor: a mouse wheel sends large
        // discrete steps (~100 per notch), a trackpad small continuous steps —
        // proportional to the delta, the feel stays smooth in both cases, like
        // the existing two-finger pinch.
        const factor = Math.pow(1.0015, -event.deltaY);
        tracker.zoomTo(view.cell * factor, event.clientX, event.clientY, rect, panDeltaX);
      } else if (panDeltaX !== 0) {
        tracker.setOffset(view.x0 + panDeltaX, view.y0);
      }
    };

    canvas.addEventListener("wheel", onWheel, { passive: false });
    return () => canvas.removeEventListener("wheel", onWheel);
  }, [tracker.zoomTo, tracker.setOffset, view.cell, view.x0]);

  const cellAt = useCallback(
    (event: ReactPointerEvent<HTMLCanvasElement>): CellPosition => {
      const canvas = event.currentTarget;
      const box = canvas.getBoundingClientRect();
      return {
        x: Math.floor(view.x0 + (event.clientX - box.left) / view.cell),
        y: Math.floor(view.y0 + (event.clientY - box.top) / view.cell),
      };
    },
    [view],
  );

  /** Like `cellAt`, without rounding — needed to target a backstitch segment
   * or a knot (Lot 8), which are not aligned on the cell grid (see
   * `tracker.toggleAtPoint`). */
  const pointAt = useCallback(
    (event: ReactPointerEvent<HTMLCanvasElement>): { gx: number; gy: number } => {
      const canvas = event.currentTarget;
      const box = canvas.getBoundingClientRect();
      return {
        gx: view.x0 + (event.clientX - box.left) / view.cell,
        gy: view.y0 + (event.clientY - box.top) / view.cell,
      };
    },
    [view],
  );

  const onPointerDown = (event: ReactPointerEvent<HTMLCanvasElement>): void => {
    event.currentTarget.setPointerCapture(event.pointerId);
    pointersRef.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (event.pointerType === "pen") penSeenRef.current = true;
    window.clearTimeout(longPressTimer.current);

    if (pointersRef.current.size >= 2) window.clearTimeout(longPressTimer.current);
    if (pointersRef.current.size >= 2 && pinchRef.current === null) {
      // Second touch: switch to pinching, whatever the active tool — it is a
      // navigation gesture, not a tool, it must work with "check", "move" and
      // "select".
      const ids = [...pointersRef.current.keys()].slice(0, 2) as [number, number];
      const p1 = pointersRef.current.get(ids[0])!;
      const p2 = pointersRef.current.get(ids[1])!;
      pinchRef.current = {
        ids,
        initialDistance: Math.hypot(p2.x - p1.x, p2.y - p1.y),
        initialCell: view.cell,
        lastMidX: (p1.x + p2.x) / 2,
        lastMidY: (p1.y + p2.y) / 2,
      };
      // StitchHaven: the first finger had started a marking drag — this was
      // a pinch all along, so take those marks back (one undo step).
      if (dragRef.current.stroke !== null && dragRef.current.stroke.value !== null) {
        tracker.undo();
      }
      // Cancel any in-progress check/selection state from the first touch: a
      // pinch must never end with a cell checked or a selection drawn by
      // accident.
      dragRef.current = { ...dragRef.current, active: false, panning: false, cell: null, point: null, stroke: null };
      if (tool === "select") tracker.setSelection(null);
      tracker.setCursor(null);
      return;
    }

    if (pointersRef.current.size > 2) return; // Third touch: ignored.

    const cell = cellAt(event);
    const point = pointAt(event);
    dragRef.current = {
      active: true,
      panning: false,
      startX: event.clientX,
      startY: event.clientY,
      lastX: event.clientX,
      lastY: event.clientY,
      cell,
      point,
      pointerType: event.pointerType,
      startTime: event.timeStamp,
      stroke: null,
    };

    if (tool === "select") {
      tracker.setSelection({ x0: cell.x, y0: cell.y, x1: cell.x, y1: cell.y });
      tracker.setCursor(cell);
      return;
    }
    if (tool === "stitch") tracker.setCursor(cell);
    const fingerOnly = event.pointerType === "touch" && penSeenRef.current;
    if (
      tool === "stitch" &&
      event.pointerType !== "mouse" &&
      !fingerOnly &&
      !tracker.locked &&
      activeLayer === "full" &&
      comfortMode === null
    ) {
      longPressTimer.current = window.setTimeout(() => {
        const drag = dragRef.current;
        if (!drag.active || drag.panning || drag.stroke !== null || drag.cell === null) return;
        const changed = tracker.fillBlock(drag.cell);
        if (changed === 0) return;
        drag.longPressed = true;
        navigator.vibrate?.(20);
        showNotice(t(changed > 0 ? "sh.track.blockFilled" : "sh.track.blockCleared", { count: Math.abs(changed) }));
      }, LONG_PRESS_MS);
    }
  };

  const onPointerMove = (event: ReactPointerEvent<HTMLCanvasElement>): void => {
    if (pointersRef.current.has(event.pointerId)) {
      pointersRef.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
    }

    if (pinchRef.current !== null) {
      const [id1, id2] = pinchRef.current.ids;
      const p1 = pointersRef.current.get(id1);
      const p2 = pointersRef.current.get(id2);
      // Both tracked touches must still be active; otherwise wait for the
      // pointerup that will end the pinch.
      if (p1 !== undefined && p2 !== undefined) {
        const distance = Math.hypot(p2.x - p1.x, p2.y - p1.y);
        const scale =
          pinchRef.current.initialDistance > 0 ? distance / pinchRef.current.initialDistance : 1;
        const nextCell = pinchRef.current.initialCell * scale;
        const midX = (p1.x + p2.x) / 2;
        const midY = (p1.y + p2.y) / 2;
        // StitchHaven: moving both fingers together pans the chart.
        const panX = (pinchRef.current.lastMidX - midX) / view.cell;
        const panY = (pinchRef.current.lastMidY - midY) / view.cell;
        pinchRef.current.lastMidX = midX;
        pinchRef.current.lastMidY = midY;
        // The pinch midpoint must stay on the same pattern cell: zoom "under
        // the fingers", not towards a corner of the screen.
        tracker.zoomTo(nextCell, midX, midY, event.currentTarget.getBoundingClientRect(), panX, panY);
      }
      return;
    }

    const drag = dragRef.current;
    const cell = cellAt(event);

    if (!drag.active) {
      // Mouse hover: the crosshair follows the pointer. With no touch in
      // progress, there is nothing else to do.
      tracker.setCursor(cell);
      return;
    }

    const pan = (): void => {
      const dx = (event.clientX - drag.lastX) / view.cell;
      const dy = (event.clientY - drag.lastY) / view.cell;
      drag.lastX = event.clientX;
      drag.lastY = event.clientY;
      tracker.setOffset(view.x0 - dx, view.y0 - dy);
    };

    if (tool === "pan") {
      pan();
      return;
    }
    if (tool === "select") {
      if (selection !== null) {
        tracker.setSelection({ ...selection, x1: cell.x, y1: cell.y });
      }
      tracker.setCursor(cell);
      return;
    }

    // StitchHaven (phase 0.2): on a touch screen, one finger marks — a drag
    // marks every full stitch it passes over; moving is two fingers. Mouse
    // drags, the lock, and the other stitch layers keep the pan below.
    if (Math.abs(event.clientX - drag.startX) + Math.abs(event.clientY - drag.startY) >= DRAG_THRESHOLD) {
      window.clearTimeout(longPressTimer.current);
    }
    const touchMarks =
      drag.pointerType !== "mouse" &&
      !(drag.pointerType === "touch" && penSeenRef.current) &&
      !tracker.locked &&
      activeLayer === "full";
    if (touchMarks) {
      if (drag.stroke === null) {
        const travelled = Math.abs(event.clientX - drag.startX) + Math.abs(event.clientY - drag.startY);
        if (travelled < DRAG_THRESHOLD || event.timeStamp - drag.startTime < STROKE_DELAY_MS) return;
        const start = drag.cell ?? cell;
        drag.stroke = { value: tracker.beginStroke(start), last: start };
        if (drag.stroke.value !== null) tracker.paintCell(start, drag.stroke.value);
      }
      const stroke = drag.stroke;
      if (stroke.last.x === cell.x && stroke.last.y === cell.y) return;
      for (const c of cellsBetween(stroke.last, cell)) {
        if (stroke.value === null) {
          // The drag started on an empty cell: start from the first markable one.
          stroke.value = tracker.beginStroke(c);
        }
        if (stroke.value !== null) tracker.paintCell(c, stroke.value);
      }
      stroke.last = cell;
      tracker.setCursor(cell);
      return;
    }

    // "Check" tool: a tap checks, a drag moves the grid. Only switch to panning
    // beyond the threshold, otherwise the slightest finger tremor would
    // prevent checking.
    if (!drag.panning) {
      const travelled = Math.abs(event.clientX - drag.startX) + Math.abs(event.clientY - drag.startY);
      if (travelled < DRAG_THRESHOLD) return;
      drag.panning = true;
      drag.lastX = event.clientX;
      drag.lastY = event.clientY;
    }
    pan();
  };

  const comfortTap = (gx: number, gy: number): void => {
    const col = Math.floor(gx);
    const row = Math.floor(gy);
    if (col < 0 || row < 0 || col >= pattern.width || row >= pattern.height) return;
    const index = row * pattern.width + col;
    if (comfortMode === "unpick") {
      const existing = comfort.unpick.find((flag) => flag.layer === "full" && flag.index === index);
      void (existing ? comfort.clearFlag(existing.id) : comfort.flag(index)).catch(() =>
        showNotice(t("sh.track.offlineAction")),
      );
      return;
    }
    const colour = highlight !== 0 ? highlight : (pattern.cells[index] ?? 0);
    if (colour === 0) {
      showNotice(t("sh.track.parkPickColour"));
      return;
    }
    const corner = (`${gy - row < 0.5 ? "t" : "b"}${gx - col < 0.5 ? "l" : "r"}`) as Corner;
    void comfort
      .park(colour, row, col, corner)
      .then(() =>
        showNotice(t("sh.track.parked", { code: pattern.palette[colour - 1]?.code ?? "" })),
      )
      .catch(() => showNotice(t("sh.track.offlineAction")));
  };

  // The Continue card asks to open at the last stitch (sessionStorage flag).
  const jumpedRef = useRef(false);
  useEffect(() => {
    if (jumpedRef.current || lastStitch === null || size.width === 0) return;
    jumpedRef.current = true;
    if (sessionStorage.getItem(JUMP_TO_LAST_KEY) !== pattern.id) return;
    sessionStorage.removeItem(JUMP_TO_LAST_KEY);
    jumpTo(lastStitch.row, lastStitch.col);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lastStitch, size.width]);

  /** Centres the view on a square (parking jump-back list, last stitch). */
  const jumpTo = (row: number, col: number): void => {
    const columns = size.width / view.cell;
    const rows = size.height / view.cell;
    tracker.setOffset(col + 0.5 - columns / 2, row + 0.5 - rows / 2);
  };

  const onPointerUp = (event: ReactPointerEvent<HTMLCanvasElement>): void => {
    pointersRef.current.delete(event.pointerId);
    window.clearTimeout(longPressTimer.current);

    if (pinchRef.current !== null) {
      if (pointersRef.current.size < 2) {
        // The pinch stops as soon as one of the two tracked touches is
        // released. The remaining touch, if any, does not resume a smooth pan
        // — a slight jump on the next gesture is accepted.
        pinchRef.current = null;
      }
      dragRef.current = { ...dragRef.current, active: false, panning: false, cell: null, point: null, stroke: null };
      return;
    }

    const drag = dragRef.current;
    // The element is only checked on release: that is what allows starting a
    // drag from anywhere without checking along the way. The targeted
    // category (`tracker.activeLayer`, Lot 8) decides whether `point` targets
    // a cell (full/half/quarter) or the nearest segment/knot
    // (backstitch/knot) — see `tracker.toggleAtPoint`.
    // StitchHaven: a quick flick that never became a marking drag is not a tap.
    const flicked =
      Math.abs(event.clientX - drag.startX) + Math.abs(event.clientY - drag.startY) >= DRAG_THRESHOLD * 2;
    const isTap =
      !drag.longPressed &&
      !(drag.pointerType === "touch" && penSeenRef.current) &&
      event.type === "pointerup" &&
      drag.active &&
      !drag.panning &&
      !flicked &&
      drag.stroke === null &&
      drag.point !== null;
    if (isTap && comfortMode !== null && drag.point !== null) {
      comfortTap(drag.point.gx, drag.point.gy);
    } else if (isTap && drag.point !== null && tool === "stitch") {
      tracker.toggleAtPoint(drag.point);
    }
    dragRef.current = { ...drag, active: false, panning: false, cell: null, point: null, stroke: null, longPressed: false };
  };

  const activeColor = highlight === 0 ? null : (counts[highlight - 1] ?? null);
  // `view.cell` continuously takes fractional values during a wheel/trackpad
  // zoom or a pinch (`zoomTo`) — rounded only for display, never for
  // rendering itself (`drawGrid` copes perfectly well with a non-integer cell
  // size).
  const roundedCell = Math.round(view.cell);
  const zoomLabel =
    roundedCell >= SYMBOL_MIN_CELL
      ? t("track.zoom.symbols", { size: roundedCell })
      : t("track.zoom.blocks", { size: roundedCell });

  const colorList = (
    <ColorList counts={counts} highlight={highlight} onToggle={tracker.toggleHighlight} />
  );

  return (
    <div className="track-layout">
      <div className="track">
        <header className="track-head">
          <button
            type="button"
            className="btn btn-icon btn-secondary"
            onClick={onBack}
            aria-label={t("track.back")}
          >
            <BackIcon size={20} />
          </button>

          <div style={{ minWidth: 0, flex: 1 }}>
            <div
              style={{
                fontFamily: "var(--font-heading)",
                fontSize: 16,
                whiteSpace: "nowrap",
                overflow: "hidden",
                textOverflow: "ellipsis",
              }}
            >
              {pattern.name}
            </div>
            <div
              className="text-muted num"
              style={{
                fontSize: 12,
                // Without this, "Row 140 · Column 100" wraps onto two lines on
                // an iPhone and makes the header a third taller.
                whiteSpace: "nowrap",
                overflow: "hidden",
                textOverflow: "ellipsis",
              }}
            >
              {t("track.position", {
                row: (cursor?.y ?? Math.round(view.y0)) + 1,
                col: (cursor?.x ?? Math.round(view.x0)) + 1,
              })}
            </div>
          </div>

          <div style={{ flex: "none", textAlign: "right" }}>
            <div className="num" style={{ fontFamily: "var(--font-heading)", fontSize: 18 }}>
              {totals.percent}%
            </div>
            <div className="text-faint" style={{ fontSize: 11 }}>
              {t("track.remaining", { count: formatNumber(totals.remaining) })}
            </div>
          </div>

          {/* StitchHaven (phase 0.2): Undo always on screen, and the lock. */}
          <button
            type="button"
            className="sh-icon-btn"
            onClick={tracker.undo}
            aria-label={t("track.undo")}
            disabled={!tracker.canUndo}
          >
            <UndoArrowIcon />
          </button>
          <button
            type="button"
            className="sh-icon-btn"
            aria-pressed={tracker.locked}
            onClick={() => {
              const next = !tracker.locked;
              tracker.setLocked(next);
              showNotice(t(next ? "sh.track.locked" : "sh.track.unlocked"));
            }}
            aria-label={t(tracker.locked ? "sh.track.unlock" : "sh.track.lock")}
          >
            {tracker.locked ? <LockIcon /> : <UnlockIcon />}
          </button>
          <button
            type="button"
            className="sh-icon-btn"
            aria-pressed={timerStart !== null}
            onClick={toggleTimer}
            aria-label={t(timerStart !== null ? "sh.track.timerStop" : "sh.track.timer")}
          >
            <TimerIcon />
          </button>
        </header>

        <div className="track-canvas-wrap" ref={wrapRef}>
          <canvas
            ref={canvasRef}
            className="track-canvas"
            style={{ cursor: tool === "pan" ? "grab" : tool === "select" ? "crosshair" : "cell" }}
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
            onPointerCancel={onPointerUp}
            onPointerLeave={onPointerUp}
          />

          <div className="track-badges">
            <span className="badge text-muted num">{zoomLabel}</span>
            <button
              type="button"
              className="badge"
              aria-haspopup="dialog"
              onClick={() => setHelpOpen(true)}
            >
              <span aria-hidden="true">?</span> {t("track.help.open")}
            </button>

          {(comfort.parking.length > 0 ||
            lastStitch !== null ||
            tracker.workArea !== null ||
            timerStart !== null) && (
            <div className="sh-parked" role="group" aria-label={t("sh.track.parkedList")}>
              {timerStart !== null && (
                <button
                  type="button"
                  className="sh-parked-chip num"
                  onClick={toggleTimer}
                  aria-label={t("sh.track.timerRunning", {
                    time: `${Math.floor(timerMinutes / 60)}:${String(timerMinutes % 60).padStart(2, "0")}`,
                  })}
                >
                  <TimerIcon size={14} />
                  {Math.floor(timerMinutes / 60)}:{String(timerMinutes % 60).padStart(2, "0")}
                </button>
              )}
              {tracker.workArea !== null && (
                <button
                  type="button"
                  className="sh-parked-chip"
                  onClick={() => tracker.setWorkArea(null)}
                >
                  {t("sh.track.workAreaClear")}
                </button>
              )}
              {lastStitch !== null && (
                <button
                  type="button"
                  className="sh-parked-chip"
                  onClick={() => jumpTo(lastStitch.row, lastStitch.col)}
                >
                  {t("sh.track.lastStitch")}
                </button>
              )}
              {comfort.parking.map((mark) => {
                const entry = pattern.palette[mark.palette_index - 1];
                return (
                  <span key={mark.id} className="sh-parked-chip">
                    <button
                      type="button"
                      onClick={() => jumpTo(mark.row, mark.col)}
                      aria-label={t("sh.track.jumpTo", { code: entry?.code ?? "" })}
                    >
                      <span
                        aria-hidden="true"
                        style={{ width: 14, height: 14, borderRadius: 4, background: entry?.hex }}
                      />
                      {entry?.code}
                    </button>
                    {comfortMode === "park" && (
                      <button
                        type="button"
                        className="sh-parked-remove"
                        onClick={() => void comfort.unpark(mark.id)}
                        aria-label={t("sh.track.unpark", { code: entry?.code ?? "" })}
                      >
                        ×
                      </button>
                    )}
                  </span>
                );
              })}
            </div>
          )}

            {selection !== null && (
              <>
                <span
                  className="badge num"
                  style={{ background: "var(--color-accent)", color: "var(--color-bg)" }}
                >
                  {t("track.selection", {
                    cols: Math.abs(selection.x1 - selection.x0) + 1,
                    rows: Math.abs(selection.y1 - selection.y0) + 1,
                  })}
                </span>
                {/* With an active colour filter, these actions only affect that
                    colour: it is the "I'm finishing this thread here" gesture. */}
                <button type="button" className="badge" onClick={() => tracker.fillSelection(1)}>
                  {t("track.fillSelection")}
                </button>
                <button type="button" className="badge" onClick={() => tracker.fillSelection(0)}>
                  {t("track.emptySelection")}
                </button>
                <button
                  type="button"
                  className="badge"
                  onClick={() => {
                    tracker.setWorkArea(selection);
                    tracker.setSelection(null);
                    tracker.setTool("stitch");
                    showNotice(t("sh.track.workAreaOn"));
                  }}
                >
                  {t("sh.track.workAreaSet")}
                </button>
                <button
                  type="button"
                  className="badge"
                  onClick={() => tracker.setSelection(null)}
                  aria-label={t("track.dropSelection")}
                >
                  ✕
                </button>
              </>
            )}

            {activeColor !== null && (
              <span className="badge">
                <span className="swatch" style={{ width: 12, height: 12, background: activeColor.hex }} />
                {t("track.filter", { dmc: activeColor.code })}
                <button
                  type="button"
                  onClick={tracker.clearHighlight}
                  aria-label={t("track.clearFilter")}
                  style={{ border: 0, background: "transparent", cursor: "pointer", fontSize: 13, padding: "0 2px" }}
                >
                  ✕
                </button>
              </span>
            )}
          </div>

          {(wide || moreOpen) && (
          <>
          <div className="toolbar" role="toolbar" aria-label={t("nav.track")}>
            <button type="button" onClick={tracker.zoomOut} aria-label={t("track.zoomOut")}>
              <MinusIcon />
            </button>
            <button type="button" onClick={tracker.zoomIn} aria-label={t("track.zoomIn")}>
              <PlusIcon />
            </button>
            <div className="sep" />
            <button
              type="button"
              aria-pressed={hideDone}
              onClick={tracker.toggleHideDone}
              aria-label={t(hideDone ? "track.showDone" : "track.hideDone")}
            >
              <EyeOffIcon />
            </button>
            <div className="sep" />
            <button
              type="button"
              aria-pressed={tool === "stitch"}
              onClick={() => {
                tracker.setTool("stitch");
                tracker.setSelection(null);
              }}
              aria-label={t("track.tool.stitch")}
            >
              <StitchIcon />
            </button>
            <button
              type="button"
              aria-pressed={tool === "pan"}
              onClick={() => tracker.setTool("pan")}
              aria-label={t("track.tool.pan")}
            >
              <PanIcon />
            </button>
            <button
              type="button"
              aria-pressed={tool === "select"}
              onClick={() => tracker.setTool("select")}
              aria-label={t("track.tool.select")}
            >
              <SelectIcon />
            </button>
            <button
              type="button"
              aria-pressed={comfortMode === "park"}
              onClick={() => setComfortMode((mode) => (mode === "park" ? null : "park"))}
              aria-label={t("sh.track.parkTool")}
            >
              <ParkIcon />
            </button>
            <button
              type="button"
              aria-pressed={comfortMode === "unpick"}
              onClick={() => setComfortMode((mode) => (mode === "unpick" ? null : "unpick"))}
              aria-label={t("sh.track.unpickTool")}
            >
              <UnpickIcon />
            </button>
          </div>

          {tool === "stitch" && (
            <div className="toolbar-layers" role="toolbar" aria-label={t("track.layer.title")}>
              <button
                type="button"
                aria-pressed={activeLayer === "full"}
                onClick={() => tracker.setActiveLayer("full")}
                aria-label={t("track.layer.full")}
              >
                <StitchIcon size={17} />
              </button>
              <button
                type="button"
                aria-pressed={activeLayer === "half"}
                onClick={() => tracker.setActiveLayer("half")}
                aria-label={t("track.layer.half")}
              >
                <HalfStitchIcon size={17} />
              </button>
              <button
                type="button"
                aria-pressed={activeLayer === "quarter"}
                onClick={() => tracker.setActiveLayer("quarter")}
                aria-label={t("track.layer.quarter")}
              >
                <QuarterStitchIcon size={17} />
              </button>
              <div className="sep" />
              {/* Backstitch / knots: targets too small for a reliable tap below
                  `SYMBOL_MIN_CELL` — disabled rather than silently inoperative,
                  see `tracker.toggleAtPoint`. */}
              <button
                type="button"
                aria-pressed={activeLayer === "backstitch"}
                onClick={() => tracker.setActiveLayer("backstitch")}
                disabled={view.cell < SYMBOL_MIN_CELL}
                aria-label={t("track.layer.backstitch")}
                title={view.cell < SYMBOL_MIN_CELL ? t("track.layer.zoomHint") : undefined}
              >
                <BackstitchIcon size={17} />
              </button>
              <button
                type="button"
                aria-pressed={activeLayer === "knot"}
                onClick={() => tracker.setActiveLayer("knot")}
                disabled={view.cell < SYMBOL_MIN_CELL}
                aria-label={t("track.layer.knot")}
                title={view.cell < SYMBOL_MIN_CELL ? t("track.layer.zoomHint") : undefined}
              >
                <FrenchKnotIcon size={17} />
              </button>
            </div>
          )}
          </>
          )}

          {chartPrefs.minimap && size.width > 0 && (
            <ShMinimap
              pattern={pattern}
              done={tracker.done}
              version={version}
              view={view}
              viewport={size}
              onJump={jumpTo}
            />
          )}

          {notice !== null && (
            <div className="sh-notice" role="status">
              {notice}
            </div>
          )}
        </div>

        {/* StitchHaven (phase 0.2): iPhone key strip and the five tools. */}
        {!wide && (
          <>
            <div className="sh-key-strip" role="group" aria-label={t("sh.track.key")}>
              {counts.map((entry) => (
                <button
                  key={entry.index}
                  type="button"
                  className="sh-key"
                  aria-pressed={highlight === entry.index}
                  aria-label={t("sh.track.highlightDmc", { dmc: entry.code })}
                  onClick={() => tracker.toggleHighlight(entry.index)}
                >
                  <span
                    className="sh-key-swatch"
                    style={{ background: cssColour(entry.hex, entry.p3), color: contrastInk(entry.hex) }}
                  >
                    {entry.symbol}
                  </span>
                  <span className="sh-key-text">
                    <strong>{entry.code}</strong>
                    <span>{t("sh.track.left", { count: formatNumber(entry.remaining) })}</span>
                  </span>
                </button>
              ))}
            </div>
            <nav className="sh-tools" aria-label={t("sh.track.tools")}>
              <button
                type="button"
                aria-pressed={tool === "stitch" && !tracker.locked && comfortMode === null}
                onClick={() => {
                  tracker.setLocked(false);
                  tracker.setTool("stitch");
                  tracker.setSelection(null);
                  setComfortMode(null);
                }}
              >
                <MarkIcon />
                {t("sh.track.mark")}
              </button>
              <button
                type="button"
                aria-pressed={comfortMode === "park"}
                onClick={() => {
                  const next = comfortMode === "park" ? null : "park";
                  setComfortMode(next);
                  if (next !== null) showNotice(t("sh.track.parkHint"));
                }}
              >
                <ParkIcon />
                {t("sh.track.park")}
              </button>
              <button
                type="button"
                aria-pressed={comfortMode === "unpick"}
                onClick={() => {
                  const next = comfortMode === "unpick" ? null : "unpick";
                  setComfortMode(next);
                  if (next !== null) showNotice(t("sh.track.unpickHint"));
                }}
              >
                <UnpickIcon />
                {t("sh.track.unpick")}
              </button>
              <button
                type="button"
                aria-pressed={highlight !== 0}
                onClick={() => (highlight !== 0 ? tracker.clearHighlight() : setDrawerOpen(true))}
                aria-label={t(highlight !== 0 ? "sh.track.highlightOff" : "sh.track.highlightPick")}
              >
                <HighlightIcon />
                {t(highlight !== 0 ? "sh.track.highlightOffShort" : "sh.track.highlight")}
              </button>
              <button
                type="button"
                aria-pressed={moreOpen}
                aria-expanded={moreOpen}
                onClick={() => setMoreOpen((open) => !open)}
                aria-label={t("sh.track.moreTools")}
              >
                <MoreIcon />
                {t("sh.track.more")}
              </button>
            </nav>
          </>
        )}

        {helpOpen && (
          <div className="drawer-backdrop" role="presentation" onClick={() => setHelpOpen(false)}>
            <div
              className="drawer"
              role="dialog"
              aria-modal="true"
              aria-label={t("track.help.title")}
              onClick={(event) => event.stopPropagation()}
            >
              <div
                style={{
                  flex: "none",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  padding: "14px 18px 8px",
                }}
              >
                <div style={{ fontFamily: "var(--font-heading)", fontSize: 18 }}>
                  {t("track.help.title")}
                </div>
                <button
                  type="button"
                  className="btn btn-icon btn-secondary"
                  onClick={() => setHelpOpen(false)}
                  aria-label={t("track.close")}
                >
                  <CloseIcon size={18} />
                </button>
              </div>
              <div style={{ flex: 1, minHeight: 0, overflow: "auto", padding: "0 18px 20px" }}>
                {TOOL_HELP.map((section) => (
                  <section key={section.title} style={{ marginBottom: 14 }}>
                    <h3 style={{ fontSize: 13, margin: "10px 0 6px" }} className="text-muted">
                      {t(section.title)}
                    </h3>
                    <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "grid", gap: 10 }}>
                      {section.items.map(({ Icon, label, description }) => (
                        <li key={label} style={{ display: "flex", gap: 12, alignItems: "flex-start" }}>
                          <span
                            aria-hidden="true"
                            style={{
                              flex: "none",
                              width: 36,
                              height: 36,
                              display: "grid",
                              placeItems: "center",
                              borderRadius: 12,
                              background: "var(--color-surface)",
                            }}
                          >
                            <Icon size={18} />
                          </span>
                          <span style={{ minWidth: 0 }}>
                            <strong style={{ display: "block", fontSize: 14 }}>{t(label)}</strong>
                            <span className="text-muted" style={{ fontSize: 13 }}>
                              {t(description)}
                            </span>
                          </span>
                        </li>
                      ))}
                    </ul>
                  </section>
                ))}
              </div>
            </div>
          </div>
        )}

        {!wide && drawerOpen && (
          <div
            className="drawer-backdrop"
            role="presentation"
            onClick={() => setDrawerOpen(false)}
          >
            <div
              className="drawer"
              role="dialog"
              aria-modal="true"
              aria-label={t("track.drawer.title")}
              onClick={(event) => event.stopPropagation()}
            >
              <div
                style={{
                  flex: "none",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  padding: "14px 18px 8px",
                }}
              >
                <div style={{ fontFamily: "var(--font-heading)", fontSize: 18 }}>
                  {t("track.drawer.title")}
                </div>
                <button
                  type="button"
                  className="btn btn-icon btn-secondary"
                  onClick={() => setDrawerOpen(false)}
                  aria-label={t("track.close")}
                >
                  <CloseIcon size={18} />
                </button>
              </div>
              <div style={{ flex: 1, minHeight: 0, overflow: "auto", padding: "0 12px 20px" }}>
                {colorList}
              </div>
            </div>
          </div>
        )}

      </div>

      {wide && (
        <aside className="side-panel">
          <div style={{ flex: "none", padding: "16px 16px 10px" }}>
            <div style={{ fontFamily: "var(--font-heading)", fontSize: 17, marginBottom: 2 }}>
              {t("track.colors")}
            </div>
            <div className="text-muted" style={{ fontSize: 12 }}>
              {t("track.drawer.hint")}
            </div>
          </div>
          <div style={{ flex: 1, minHeight: 0, overflow: "auto", padding: "0 10px 14px" }}>
            {colorList}
          </div>
          <div
            className="text-muted"
            style={{
              flex: "none",
              padding: "12px 16px",
              borderTop: "1px solid var(--color-divider)",
              fontSize: 12,
            }}
          >
            {t("track.remainingStitches", {
              count: formatNumber(totals.remaining),
              skeins: totals.skeinsRemaining,
            })}
          </div>
        </aside>
      )}
    </div>
  );
}
