// StitchHaven (phase 0.6): Create mode — the routes in backend/app/api/create.py.
import { apiFetch } from "./api";
import { json } from "./shComfort";

export type Preset = "beginner" | "classic" | "detailed" | "pixel";

export interface Design {
  id: string;
  name: string;
  image_width: number;
  image_height: number;
  pattern_id: string | null;
}

export interface Crop {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface Fabric {
  id: string;
  name: string;
  type: string;
  hex: string;
}

export interface FabricSuggestion {
  fabric: Fabric;
  reason: "matches_background" | "light_classic" | "dark_glow" | "soft_neutral";
  unstitched_percent: number;
  low_contrast_percent: number;
}

export interface QualityReport {
  colours: number;
  stitches: number;
  lone_stitches: number;
  lone_percent: number;
  average_patch: number;
  rare_colours: number;
  thread_changes_per_row: number;
  thread_changes: "low" | "medium" | "high";
  skeins: number;
  waste_percent: number;
  busy_rows: number;
  scattered_colours: number;
  grade: "very_easy" | "good" | "fair" | "challenging";
  /** StitchHaven (ADR 0025): lone stitches kept on purpose, not in lone_stitches. */
  kept_spots: number;
}

export interface Version {
  id: string;
  preset: Preset;
  width: number;
  height: number;
  grid: string;
  palette: {
    code: string;
    name: string;
    hex: string;
    count: number;
    low_contrast: boolean;
  }[];
  report: QualityReport;
  finished_inches: [number, number];
  /** StitchHaven (ADR 0025): outlines x1, y1, x2, y2 between grid corners. */
  backstitch: [number, number, number, number][];
  backstitch_colour: number;
  faces: number;
  small_faces: number;
  /** StitchHaven (ADR 0029): lines of lettering kept readable. */
  text_lines: number;
  /** A width that would make the smallest lettering clear; null when it already is. */
  text_readable_width: number | null;
}

export interface VersionRequest {
  crop: Crop;
  width: number;
  fabric_id: string;
  count: number;
  over_two: boolean;
  /** StitchHaven: the kind of fabric (see fetchFabricKinds). */
  fabric_kind?: string;
  remove_background: boolean;
  outlines: boolean;
  /** StitchHaven: a chosen height (the picture is trimmed to fit); null: its shape. */
  height: number | null;
  /** StitchHaven: at most this many colours in every version; null: each its own. */
  max_colours: number | null;
}

export async function uploadDesign(file: File): Promise<Design> {
  const body = new FormData();
  body.append("file", file);
  const response = await apiFetch("/api/create/designs", {
    method: "POST",
    body,
  });
  if (!response.ok) {
    const detail = (await response.json().catch(() => null)) as {
      detail?: { message?: string };
    } | null;
    throw new Error(detail?.detail?.message ?? `HTTP ${response.status}`);
  }
  return (await response.json()) as Design;
}

export const designImageUrl = (id: string, max = 1024): string =>
  `/api/create/designs/${id}/image?max=${max}`;
export const fetchFabrics = (): Promise<Fabric[]> => json("/create/fabrics");
export const suggestFabrics = (
  id: string,
  crop: Crop,
  width: number,
  height: number | null = null,
): Promise<{
  width: number;
  height: number;
  suggestions: FabricSuggestion[];
}> =>
  json(`/create/designs/${id}/fabrics`, {
    method: "POST",
    body: JSON.stringify(
      height === null ? { crop, width } : { crop, width, height },
    ),
  });
export const makeVersions = (
  id: string,
  request: VersionRequest,
): Promise<Version[]> =>
  json(`/create/designs/${id}/versions`, {
    method: "POST",
    body: JSON.stringify(request),
  });
export const fixConfetti = (id: string, versionId: string): Promise<Version> =>
  json(`/create/designs/${id}/versions/${versionId}/fix-confetti`, {
    method: "POST",
  });
export const startStitching = (
  id: string,
  versionId: string,
  name: string,
): Promise<{ pattern_id: string }> =>
  json(`/create/designs/${id}/versions/${versionId}/start`, {
    method: "POST",
    body: JSON.stringify({ name }),
  });

/** StitchHaven: a kind of fabric (Aida, evenweave, linen, ...) and its counts. */
export interface FabricKind {
  id: string;
  name: string;
  counts: number[];
  over_two: "never" | "optional" | "usual";
  default_count: number;
}

export const fetchFabricKinds = (): Promise<FabricKind[]> =>
  json("/create/fabric-kinds");
/** StitchHaven (ADR 0027): where the main subject is, for "Crop to the subject". */
export const findSubject = (
  id: string,
): Promise<{ found: boolean; crop: Crop | null }> =>
  json(`/create/designs/${id}/subject`);
