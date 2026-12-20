/**
 * StitchHaven (phase 0.7): "Stitched" display mode in the editor. Each square is drawn
 * as two crossed strands in the thread colour on a woven fabric, so you can judge how
 * the finished piece will look rather than how the chart reads.
 */

import type { GridView } from "./render";
import type { EditChart } from "./shEditor";

function shade(hex: string, amount: number): string {
  const n = Number.parseInt(hex.slice(1), 16);
  const f = (c: number): number => Math.max(0, Math.min(255, Math.round(c + amount * 255)));
  return `rgb(${f((n >> 16) & 255)}, ${f((n >> 8) & 255)}, ${f(n & 255)})`;
}

export function drawStitchedPreview(
  canvas: HTMLCanvasElement,
  chart: EditChart,
  view: GridView,
  fabricHex: string,
): void {
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  if (width === 0 || height === 0) return;
  const ratio = Math.min(window.devicePixelRatio || 1, 2);
  if (canvas.width !== Math.round(width * ratio)) canvas.width = Math.round(width * ratio);
  if (canvas.height !== Math.round(height * ratio)) canvas.height = Math.round(height * ratio);
  const g = canvas.getContext("2d");
  if (g === null) return;
  g.setTransform(ratio, 0, 0, ratio, 0, 0);
  const { cell, x0, y0 } = view;

  g.fillStyle = "#8a8a8a";
  g.fillRect(0, 0, width, height);
  const left = Math.max(0, Math.floor(x0));
  const top = Math.max(0, Math.floor(y0));
  const right = Math.min(chart.width, Math.ceil(x0 + width / cell));
  const bottom = Math.min(chart.height, Math.ceil(y0 + height / cell));
  g.fillStyle = fabricHex;
  g.fillRect((0 - x0) * cell, (0 - y0) * cell, chart.width * cell, chart.height * cell);

  // Aida holes at the corners of every square, when there is room to see them.
  if (cell >= 6) {
    g.fillStyle = shade(fabricHex, -0.18);
    const hole = Math.max(0.8, cell * 0.08);
    for (let y = top; y <= bottom; y++) {
      for (let x = left; x <= right; x++) {
        g.fillRect((x - x0) * cell - hole / 2, (y - y0) * cell - hole / 2, hole, hole);
      }
    }
  }

  const inset = cell * 0.14;
  g.lineCap = "round";
  const strand = (ax: number, ay: number, bx: number, by: number, hex: string, under: boolean): void => {
    g.strokeStyle = shade(hex, under ? -0.12 : 0.04);
    g.lineWidth = Math.max(1, cell * 0.26);
    g.beginPath();
    g.moveTo(ax, ay);
    g.lineTo(bx, by);
    g.stroke();
  };

  for (let y = top; y < bottom; y++) {
    for (let x = left; x < right; x++) {
      const i = y * chart.width + x;
      const px = (x - x0) * cell;
      const py = (y - y0) * cell;
      const a = px + inset;
      const b = px + cell - inset;
      const c = py + inset;
      const d = py + cell - inset;
      const full = chart.full[i]!;
      if (full !== 0) {
        const hex = chart.palette[full - 1]?.hex ?? "#000000";
        strand(a, d, b, c, hex, true); // "/" underneath
        strand(a, c, b, d, hex, false); // "\" on top
        continue;
      }
      const half = chart.half[i]!;
      if (half !== 0) {
        const hex = chart.palette[half - 1]?.hex ?? "#000000";
        if (chart.halfDir[i] === 2) strand(a, c, b, d, hex, false);
        else strand(a, d, b, c, hex, false);
      }
      for (let slot = 0; slot < 4; slot++) {
        const value = chart.slots[i * 4 + slot]!;
        if (value === 0) continue;
        const hex = chart.palette[value - 1]?.hex ?? "#000000";
        const cx = px + cell / 2;
        const cy = py + cell / 2;
        const ox = slot % 2 === 0 ? a : b;
        const oy = slot < 2 ? c : d;
        strand(ox, oy, cx, cy, hex, false);
      }
    }
  }

  g.lineWidth = Math.max(1.2, cell * 0.12);
  for (const line of chart.backstitch) {
    g.strokeStyle = shade(chart.palette[line.paletteIndex - 1]?.hex ?? "#000000", -0.05);
    g.beginPath();
    g.moveTo((line.x1 - x0) * cell, (line.y1 - y0) * cell);
    g.lineTo((line.x2 - x0) * cell, (line.y2 - y0) * cell);
    g.stroke();
  }
  for (const knot of chart.knots) {
    const hex = chart.palette[knot.paletteIndex - 1]?.hex ?? "#000000";
    const px = (knot.x - x0) * cell;
    const py = (knot.y - y0) * cell;
    const r = Math.max(1.5, cell * 0.28);
    g.fillStyle = shade(hex, -0.1);
    g.beginPath();
    g.arc(px, py, r, 0, Math.PI * 2);
    g.fill();
    g.fillStyle = shade(hex, 0.12);
    g.beginPath();
    g.arc(px - r * 0.25, py - r * 0.25, r * 0.45, 0, Math.PI * 2);
    g.fill();
  }
}
