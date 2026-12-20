/** StitchHaven (phase 0.7): chart downloads and saving hand edits (ADR 0012). */

import { authRequest } from "./auth";

export type PdfKind = "pattern_keeper" | "print";
export type Paper = "letter" | "a4";

const base = (id: string): string => `/api/patterns/${encodeURIComponent(id)}/export`;

export const pdfExportUrl = (id: string, kind: PdfKind, paper: Paper): string =>
  `${base(id)}/pdf?kind=${kind}&paper=${paper}`;
export const pngExportUrl = (id: string, square = 8): string => `${base(id)}/png?square=${square}`;
export const csvExportUrl = (id: string): string => `${base(id)}/csv`;

export interface EditThread {
  brand: string;
  code: string;
  name: string;
  rgb_hex: string;
  strands_full?: number | null;
  strands_back?: number | null;
  blend_brand?: string | null;
  blend_code?: string | null;
  blend_strands?: number | null;
}

export interface ChartEditBody {
  palette: EditThread[];
  full: number[];
  half: number[] | null;
  half_dir: number[] | null;
  slots: number[] | null;
  backstitch: Array<{ x1: number; y1: number; x2: number; y2: number; palette_index: number }>;
  knots: Array<{ x: number; y: number; palette_index: number }>;
  dry_run?: boolean;
}

export interface ChartEditResult {
  changed_squares: number;
  progress_lost: number;
  saved: boolean;
}

export const saveChartEdit = (id: string, body: ChartEditBody): Promise<ChartEditResult> =>
  authRequest(`/patterns/${encodeURIComponent(id)}/chart`, {
    method: "PUT",
    body: JSON.stringify(body),
  });
