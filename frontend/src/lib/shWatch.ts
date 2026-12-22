// StitchHaven (ADR 0033): the watch folder — backend/app/api/watch_folder.py.
import { apiFetch, errorFrom } from "./api";

export interface WatchWaiting {
  job_id: string;
  /** Where it is in the watch folder, folders included. */
  file: string;
  found_at: string;
  /** Still being read. */
  reading: boolean;
}

export interface WatchFolderState {
  available: boolean;
  interval_minutes: number;
  last_look: string | null;
  looking: boolean;
  waiting: WatchWaiting[];
}

async function call<T>(path: string, init?: RequestInit): Promise<T | null> {
  const response = await apiFetch(`/api${path}`, {
    ...init,
    headers: { Accept: "application/json", "Content-Type": "application/json" },
  });
  if (!response.ok) throw await errorFrom(response);
  return response.status === 204 ? null : ((await response.json()) as T);
}

export const fetchWatchFolder = async (): Promise<WatchFolderState> =>
  (await call<WatchFolderState>("/watch-folder")) as WatchFolderState;
export const lookInWatchFolder = async (): Promise<{ found: number }> =>
  (await call<{ found: number }>("/watch-folder/look", { method: "POST" })) as {
    found: number;
  };
export const removeFromWatchList = async (jobId: string): Promise<void> => {
  await call(`/watch-folder/${jobId}/remove`, { method: "POST" });
};
