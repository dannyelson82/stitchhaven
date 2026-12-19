// StitchHaven (phase 0.4): settings, parking marks, unpick flags and stats by
// day — the routes in backend/app/api/comfort.py.
import { apiFetch } from "./api";

/** Set by the Continue card so the tracker opens at the last stitch. */
export const JUMP_TO_LAST_KEY = "sh.jumpToLast";

export type Corner = "tl" | "tr" | "bl" | "br";

export interface ParkingMark {
  id: string;
  palette_index: number;
  row: number;
  col: number;
  corner: Corner;
  created_at: string;
}

export interface UnpickFlag {
  id: string;
  layer: "full" | "half" | "quarter" | "slot" | "backstitch" | "knot";
  index: number;
  note: string | null;
  created_at: string;
}

export interface UserSettings {
  day_ends_at: string;
  time_zone: string;
  show_streak: boolean;
  /** Phase 0.5: thread allowance for skein estimates, 0 to 50. */
  waste_percent: number;
}

export interface PatternStats {
  today: string;
  today_stitches: number;
  total_stitches: number;
  done_stitches: number;
  remaining: number;
  days: { date: string; stitches: number }[];
  streak: number;
  show_streak: boolean;
  average_per_day: number;
  finish_estimate: string | null;
  target_date: string | null;
  per_day_for_target: number | null;
  day_ends_at: string;
  time_zone: string;
}

export async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(`/api${path}`, {
    ...init,
    headers: { Accept: "application/json", "Content-Type": "application/json" },
  });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export const fetchParking = (id: string): Promise<ParkingMark[]> =>
  json(`/patterns/${id}/parking`);
export const addParking = (
  id: string,
  mark: { palette_index: number; row: number; col: number; corner: Corner },
): Promise<ParkingMark> =>
  json(`/patterns/${id}/parking`, {
    method: "POST",
    body: JSON.stringify(mark),
  });
export const removeParking = (id: string, markId: string): Promise<void> =>
  json(`/patterns/${id}/parking/${markId}`, { method: "DELETE" });

export const fetchUnpick = (id: string): Promise<UnpickFlag[]> =>
  json(`/patterns/${id}/unpick`);
export const addUnpick = (
  id: string,
  flag: { layer: UnpickFlag["layer"]; index: number; note?: string },
): Promise<UnpickFlag> =>
  json(`/patterns/${id}/unpick`, {
    method: "POST",
    body: JSON.stringify(flag),
  });
export const removeUnpick = (id: string, flagId: string): Promise<void> =>
  json(`/patterns/${id}/unpick/${flagId}`, { method: "DELETE" });

export const fetchSettings = (): Promise<UserSettings> => json("/settings");
export const saveSettings = (
  changes: Partial<UserSettings>,
): Promise<UserSettings> =>
  json("/settings", { method: "PUT", body: JSON.stringify(changes) });

export const fetchPatternStats = (
  id: string,
  target?: string,
): Promise<PatternStats> =>
  json(
    `/patterns/${id}/stats${target ? `?target=${encodeURIComponent(target)}` : ""}`,
  );

/** The browser's time zone, e.g. "America/Chicago". */
export function browserTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

export interface TimerSession {
  id: string;
  started_at: string;
  ended_at: string | null;
  stitch_count: number;
  minutes: number;
}

export const fetchTimer = (id: string): Promise<TimerSession[]> => json(`/patterns/${id}/timer`);
export const startTimer = (id: string): Promise<TimerSession> =>
  json(`/patterns/${id}/timer/start`, { method: "POST" });
export const stopTimer = (id: string): Promise<TimerSession> =>
  json(`/patterns/${id}/timer/stop`, { method: "POST" });
