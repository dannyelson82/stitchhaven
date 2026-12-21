// StitchHaven: Create's "View full screen" for the versions in Pick a version.
// Zoom (buttons, mouse wheel, pinch), drag to move, switch versions, pick one.
import { useCallback, useEffect, useRef, useState } from "react";
import type { PointerEvent as ReactPointerEvent } from "react";

import { useT } from "../i18n";
import type { TranslationKey } from "../i18n/fr";
import { base64ToBytes, decodeUint16Layer } from "../lib/codec";
import type { Version } from "../lib/shCreate";

/** Draws a version (stitches, and backstitch when there is some) on a canvas. */
export function drawVersion(
  canvas: HTMLCanvasElement,
  version: Version,
  fabricHex: string,
): void {
  const cells = decodeUint16Layer(base64ToBytes(version.grid));
  // StitchHaven (ADR 0025): drawn 4× so backstitch outlines fit between stitches.
  const scale = version.backstitch.length > 0 ? 4 : 1;
  canvas.width = version.width * scale;
  canvas.height = version.height * scale;
  const g = canvas.getContext("2d");
  if (g === null) return;
  const flat = document.createElement("canvas");
  flat.width = version.width;
  flat.height = version.height;
  const f = flat.getContext("2d");
  if (f === null) return;
  const image = f.createImageData(version.width, version.height);
  const rgb = (hex: string): number[] =>
    [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  const colours = [rgb(fabricHex), ...version.palette.map((p) => rgb(p.hex))];
  cells.forEach((value, i) => {
    const [r, gg, b] = colours[value] ?? [255, 0, 255];
    image.data.set([r ?? 0, gg ?? 0, b ?? 0, 255], i * 4);
  });
  f.putImageData(image, 0, 0);
  g.imageSmoothingEnabled = false;
  g.drawImage(flat, 0, 0, canvas.width, canvas.height);
  const outline = version.palette[version.backstitch_colour - 1];
  if (outline !== undefined) {
    g.strokeStyle = outline.hex;
    g.lineWidth = 1.5;
    g.lineCap = "round";
    g.beginPath();
    for (const [x1, y1, x2, y2] of version.backstitch) {
      g.moveTo(x1 * scale, y1 * scale);
      g.lineTo(x2 * scale, y2 * scale);
    }
    g.stroke();
  }
}

const MAX_ZOOM = 40; // screen pixels per stitch
const STEP = 1.5;

interface View {
  zoom: number; // screen pixels per stitch
  x: number; // chart's top-left corner on screen
  y: number;
}

export function ShVersionViewer({
  versions,
  current,
  fabricHex,
  names,
  onShow,
  onPick,
  onClose,
}: {
  versions: Version[];
  current: string;
  fabricHex: string;
  names: (preset: string) => TranslationKey;
  onShow: (preset: string) => void;
  onPick: (preset: string) => void;
  onClose: () => void;
}) {
  const t = useT();
  const version = versions.find((v) => v.preset === current) ?? versions[0];
  const stage = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [view, setView] = useState<View>({ zoom: 1, x: 0, y: 0 });
  const [fit, setFit] = useState(1);
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const pinch = useRef<{ distance: number; zoom: number } | null>(null);

  const fitView = useCallback((): void => {
    const box = stage.current?.getBoundingClientRect();
    if (box === undefined || version === undefined) return;
    const zoom = Math.min(
      box.width / version.width,
      box.height / version.height,
    );
    setFit(zoom);
    setView({
      zoom,
      x: (box.width - version.width * zoom) / 2,
      y: (box.height - version.height * zoom) / 2,
    });
  }, [version]);

  useEffect(() => {
    if (canvas.current !== null && version !== undefined) {
      drawVersion(canvas.current, version, fabricHex);
    }
    fitView();
  }, [version, fabricHex, fitView]);

  useEffect(() => {
    window.addEventListener("resize", fitView);
    return () => window.removeEventListener("resize", fitView);
  }, [fitView]);

  // The latest onClose, without re-running the full-screen effect on every render.
  const closeRef = useRef(onClose);
  closeRef.current = onClose;

  // Real full screen where the browser allows it; the viewer fills the window anyway.
  useEffect(() => {
    const root = document.documentElement;
    let entered = false;
    if (document.fullscreenElement === null && root.requestFullscreen) {
      root
        .requestFullscreen()
        .then(() => {
          entered = true;
        })
        .catch(() => undefined);
    }
    const left = (): void => {
      if (entered && document.fullscreenElement === null) closeRef.current();
    };
    document.addEventListener("fullscreenchange", left);
    return () => {
      document.removeEventListener("fullscreenchange", left);
      if (document.fullscreenElement !== null) {
        void document.exitFullscreen().catch(() => undefined);
      }
    };
  }, []);

  /** Zoom to ``zoom``, keeping the chart point under (cx, cy) in place. */
  const zoomAt = useCallback(
    (zoom: number, cx?: number, cy?: number): void => {
      setView((old) => {
        const box = stage.current?.getBoundingClientRect();
        const px = cx ?? (box?.width ?? 0) / 2;
        const py = cy ?? (box?.height ?? 0) / 2;
        const next = Math.min(MAX_ZOOM, Math.max(fit, zoom));
        const k = next / old.zoom;
        return {
          zoom: next,
          x: px - (px - old.x) * k,
          y: py - (py - old.y) * k,
        };
      });
    },
    [fit],
  );

  const index = versions.findIndex((v) => v.preset === current);
  const go = useCallback(
    (step: number): void => {
      const next = versions[(index + step + versions.length) % versions.length];
      if (next !== undefined) onShow(next.preset);
    },
    [index, versions, onShow],
  );

  useEffect(() => {
    const key = (event: KeyboardEvent): void => {
      if (event.key === "Escape") onClose();
      else if (event.key === "ArrowRight") go(1);
      else if (event.key === "ArrowLeft") go(-1);
      else if (event.key === "+" || event.key === "=") zoomAt(view.zoom * STEP);
      else if (event.key === "-") zoomAt(view.zoom / STEP);
      else if (event.key === "0") fitView();
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [onClose, go, zoomAt, fitView, view.zoom]);

  const local = (event: {
    clientX: number;
    clientY: number;
  }): [number, number] => {
    const box = stage.current?.getBoundingClientRect();
    return [event.clientX - (box?.left ?? 0), event.clientY - (box?.top ?? 0)];
  };

  const down = (event: ReactPointerEvent<HTMLDivElement>): void => {
    event.currentTarget.setPointerCapture(event.pointerId);
    pointers.current.set(event.pointerId, {
      x: event.clientX,
      y: event.clientY,
    });
    if (pointers.current.size === 2) {
      const [a, b] = [...pointers.current.values()];
      pinch.current = {
        distance: Math.hypot(a!.x - b!.x, a!.y - b!.y),
        zoom: view.zoom,
      };
    }
  };
  const move = (event: ReactPointerEvent<HTMLDivElement>): void => {
    const before = pointers.current.get(event.pointerId);
    if (before === undefined) return;
    pointers.current.set(event.pointerId, {
      x: event.clientX,
      y: event.clientY,
    });
    if (pointers.current.size === 2 && pinch.current !== null) {
      const [a, b] = [...pointers.current.values()];
      const distance = Math.hypot(a!.x - b!.x, a!.y - b!.y);
      const [cx, cy] = local({
        clientX: (a!.x + b!.x) / 2,
        clientY: (a!.y + b!.y) / 2,
      });
      zoomAt(pinch.current.zoom * (distance / pinch.current.distance), cx, cy);
      return;
    }
    const dx = event.clientX - before.x;
    const dy = event.clientY - before.y;
    setView((old) => ({ ...old, x: old.x + dx, y: old.y + dy }));
  };
  const up = (event: ReactPointerEvent<HTMLDivElement>): void => {
    pointers.current.delete(event.pointerId);
    if (pointers.current.size < 2) pinch.current = null;
  };

  if (version === undefined) return null;
  const percent = Math.round((view.zoom / fit) * 100);
  return (
    <div
      className="sh-viewer"
      role="dialog"
      aria-modal="true"
      aria-label={t("sh.create.viewerTitle", {
        name: t(names(version.preset)),
      })}
    >
      <div className="sh-viewer-bar">
        <div
          className="sh-viewer-tabs"
          role="radiogroup"
          aria-label={t("sh.create.pickTitle")}
        >
          {versions.map((v) => (
            <button
              key={v.id}
              type="button"
              role="radio"
              aria-checked={v.preset === version.preset}
              className={
                v.preset === version.preset
                  ? "btn btn-primary"
                  : "btn btn-secondary"
              }
              onClick={() => onShow(v.preset)}
            >
              {t(names(v.preset))}
            </button>
          ))}
        </div>
        <span className="sh-viewer-size num">
          {t("sh.create.stitchSize", {
            width: version.width,
            height: version.height,
          })}{" "}
          · {t("sh.create.colourCount", { count: version.report.colours })}
        </span>
        <div className="sh-viewer-tools">
          <button
            type="button"
            className="btn btn-secondary"
            aria-label={t("sh.create.zoomOut")}
            onClick={() => zoomAt(view.zoom / STEP)}
          >
            −
          </button>
          <span
            className="num"
            aria-live="polite"
            style={{ minWidth: 48, textAlign: "center" }}
          >
            {percent}%
          </span>
          <button
            type="button"
            className="btn btn-secondary"
            aria-label={t("sh.create.zoomIn")}
            onClick={() => zoomAt(view.zoom * STEP)}
          >
            +
          </button>
          <button type="button" className="btn btn-secondary" onClick={fitView}>
            {t("sh.create.zoomFit")}
          </button>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => {
              onPick(version.preset);
              onClose();
            }}
          >
            {t("sh.create.useVersion")}
          </button>
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            {t("sh.create.closeViewer")}
          </button>
        </div>
      </div>
      <div
        ref={stage}
        className="sh-viewer-stage"
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={up}
        onWheel={(event) => {
          const [cx, cy] = local(event);
          zoomAt(view.zoom * (event.deltaY < 0 ? 1.2 : 1 / 1.2), cx, cy);
        }}
        onDoubleClick={(event) => {
          const [cx, cy] = local(event);
          zoomAt(view.zoom * 2, cx, cy);
        }}
      >
        <canvas
          ref={canvas}
          className="sh-viewer-chart"
          aria-label={t("sh.create.viewerChart")}
          role="img"
          style={{
            width: version.width * view.zoom,
            height: version.height * view.zoom,
            transform: `translate(${view.x}px, ${view.y}px)`,
          }}
        />
      </div>
      <p className="sh-viewer-help text-muted">{t("sh.create.viewerHelp")}</p>
    </div>
  );
}
