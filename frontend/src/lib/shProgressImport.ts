// StitchHaven (phase 0.8, ADR 0014): progress from other apps (screenshots, paper charts).
import { apiFetch, errorFrom, type ApiProgressSyncResponse } from "./api";

export type PictureSource = "screenshot" | "paper";

export interface ImportSource {
  id: string;
  kind: "picture" | "file";
  available: boolean;
}

/** Corners as fractions of the picture: top-left, top-right, bottom-right, bottom-left. */
export type Corners = [[number, number], [number, number], [number, number], [number, number]];

export interface Area {
  firstRow: number;
  firstCol: number;
  rows: number;
  cols: number;
}

export interface PictureResult {
  rows: number;
  cols: number;
  first_row: number;
  first_col: number;
  done: string;
  unsure: string;
  found: number;
  unsure_count: number;
  suggested_shift_rows: number;
  suggested_shift_cols: number;
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(`/api${path}`, init);
  if (!response.ok) throw await errorFrom(response);
  return (await response.json()) as T;
}

export interface FileResult extends PictureResult {
  unmarked: number;
  first_stitched: string | null;
  last_stitched: string | null;
  other_parts: boolean;
}

export function analyseFile(patternId: string, file: File, source: string): Promise<FileResult> {
  const body = new FormData();
  body.append("file", file);
  body.append("source", source);
  return json(`/patterns/${encodeURIComponent(patternId)}/progress-import/file`, {
    method: "POST",
    body,
  });
}

export const fetchImportSources = (): Promise<ImportSource[]> => json("/progress-import/sources");

export function analysePicture(
  patternId: string,
  file: File,
  source: PictureSource,
  corners: Corners,
  area: Area,
): Promise<PictureResult> {
  const body = new FormData();
  body.append("file", file);
  body.append("source", source);
  body.append("corners", JSON.stringify(corners));
  body.append("first_row", String(area.firstRow));
  body.append("first_col", String(area.firstCol));
  body.append("rows", String(area.rows));
  body.append("cols", String(area.cols));
  return json(`/patterns/${encodeURIComponent(patternId)}/progress-import/picture`, {
    method: "POST",
    body,
  });
}

/** One progress change labelled `import:<source>`: not counted as today's stitching. */
export function sendImportedProgress(
  patternId: string,
  baseVersion: number,
  indices: number[],
  stitched: boolean,
  source: string,
): Promise<ApiProgressSyncResponse> {
  return json(`/patterns/${encodeURIComponent(patternId)}/progress`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      base_version: baseVersion,
      ops: indices.map((index) => ({ layer: "full", index, stitched })),
      source: `import:${source}`,
    }),
  });
}

export interface Placement {
  /** Chart squares (row-major index) found finished and not yet marked: what gets added. */
  toAdd: number[];
  /** Found squares per palette index (whether or not already marked). */
  perColour: Map<number, number>;
  alreadyMarked: number;
  /** Found squares that land outside the chart or on a square with no stitch. */
  offChart: number;
  unsureIncluded: number;
}

/** Where the found squares land on the chart, after moving them by `shift`. */
export function placeFound(
  done: Uint8Array,
  unsure: Uint8Array,
  result: Pick<PictureResult, "rows" | "cols" | "first_row" | "first_col">,
  shift: { rows: number; cols: number },
  chart: { width: number; height: number; full: Uint16Array; marked: Uint8Array },
  leaveOutUnsure: boolean,
): Placement {
  const placement: Placement = {
    toAdd: [],
    perColour: new Map(),
    alreadyMarked: 0,
    offChart: 0,
    unsureIncluded: 0,
  };
  for (let r = 0; r < result.rows; r++) {
    for (let c = 0; c < result.cols; c++) {
      const local = r * result.cols + c;
      if (!done[local]) continue;
      if (leaveOutUnsure && unsure[local]) continue;
      const row = result.first_row + r + shift.rows;
      const col = result.first_col + c + shift.cols;
      if (row < 0 || col < 0 || row >= chart.height || col >= chart.width) {
        placement.offChart++;
        continue;
      }
      const index = row * chart.width + col;
      const colour = chart.full[index] ?? 0;
      if (colour === 0) {
        placement.offChart++;
        continue;
      }
      if (unsure[local]) placement.unsureIncluded++;
      placement.perColour.set(colour, (placement.perColour.get(colour) ?? 0) + 1);
      if (chart.marked[index]) placement.alreadyMarked++;
      else placement.toAdd.push(index);
    }
  }
  return placement;
}
