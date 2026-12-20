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
  /** A symbol picked in the editor; null keeps the current one (or lets the server pick). */
  symbol?: string | null;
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
  remember_symbols?: boolean;
}

export interface ChartEditResult {
  changed_squares: number;
  progress_lost: number;
  saved: boolean;
  /** Thread numbers of look-alike colours whose symbols share a shape. */
  symbol_clashes: Array<[string, string]>;
}

export interface ChartSymbol {
  char: string;
  family: string;
  tier: number;
}

let symbolSet: Promise<ChartSymbol[]> | null = null;
/** The StitchHaven symbol set, fetched once. */
export const fetchSymbols = (): Promise<ChartSymbol[]> => {
  symbolSet ??= authRequest<ChartSymbol[]>("/symbols").catch((error: unknown) => {
    symbolSet = null;
    throw error;
  });
  return symbolSet;
};

export const fetchRememberedSymbols = (): Promise<Array<{ thread: string; symbol: string }>> =>
  authRequest("/symbols/memory");
export const forgetRememberedSymbols = (): Promise<void> =>
  authRequest("/symbols/memory", { method: "DELETE" });
export const symbolTestSheetUrl = (paper: Paper): string => `/api/symbols/test-sheet.pdf?paper=${paper}`;

export const saveChartEdit = (id: string, body: ChartEditBody): Promise<ChartEditResult> =>
  authRequest(`/patterns/${encodeURIComponent(id)}/chart`, {
    method: "PUT",
    body: JSON.stringify(body),
  });
