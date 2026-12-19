// StitchHaven (phase 0.4): a small overview of the whole chart with the
// visible area outlined. Tap it to jump there.
import { useEffect, useRef } from "react";

import { useT } from "../i18n";
import { drawThumbnail, readGridTheme, type GridView } from "../pattern/render";
import type { Pattern, Progress } from "../pattern/types";

interface Props {
  pattern: Pattern;
  done: Progress;
  version: number;
  view: GridView;
  viewport: { width: number; height: number };
  onJump: (row: number, col: number) => void;
}

const SIZE = 132;

export function ShMinimap({
  pattern,
  done,
  version,
  view,
  viewport,
  onJump,
}: Props) {
  const t = useT();
  const ref = useRef<HTMLCanvasElement>(null);
  const scale = Math.min(SIZE / pattern.width, SIZE / pattern.height);
  const width = Math.max(24, Math.round(pattern.width * scale));
  const height = Math.max(24, Math.round(pattern.height * scale));

  useEffect(() => {
    const canvas = ref.current;
    if (canvas === null) return;
    if (!drawThumbnail(canvas, pattern, done, readGridTheme(canvas))) return;
    const g = canvas.getContext("2d");
    if (g === null) return;
    g.strokeStyle =
      getComputedStyle(canvas).getPropertyValue("--color-accent").trim() ||
      "#1a7f74";
    g.lineWidth = 2;
    g.strokeRect(
      view.x0 * scale,
      view.y0 * scale,
      (viewport.width / view.cell) * scale,
      (viewport.height / view.cell) * scale,
    );
  }, [pattern, done, version, view, viewport, scale]);

  return (
    <canvas
      ref={ref}
      className="sh-minimap"
      role="button"
      aria-label={t("sh.track.minimap")}
      style={{ width, height }}
      onClick={(event) => {
        const box = event.currentTarget.getBoundingClientRect();
        onJump(
          Math.floor((event.clientY - box.top) / scale),
          Math.floor((event.clientX - box.left) / scale),
        );
      }}
    />
  );
}
