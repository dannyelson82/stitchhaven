// StitchHaven (phase 0.5): threads, calibration, stash, shopping list — the
// routes in backend/app/api/threads.py.
import { json } from "./shComfort";
import type { Lab } from "./shColour";

export interface Thread {
  brand: string;
  code: string;
  name: string;
  hex: string;
  p3: string;
  lab: Lab;
  original_hex: string;
  original_lab: Lab;
  checked_at: string | null;
  notes: string | null;
}

export interface Conversion {
  thread: Thread;
  confidence: "official" | "reconciled" | "single-source" | "nearest";
  delta_e: number;
}

export interface StashThread {
  brand: string;
  code: string;
  name: string;
  hex: string;
  skeins: number;
}

export interface ShoppingLine {
  brand: string;
  code: string;
  name: string;
  hex: string;
  needed: number;
  owned: number;
  to_buy: number;
  projects: { pattern_id: string; pattern_name: string; skeins: number }[];
}

export interface Shopping {
  waste_percent: number;
  lines: ShoppingLine[];
}

const enc = encodeURIComponent;

export const fetchThreads = (brand = "DMC"): Promise<Thread[]> =>
  json(`/threads?brand=${enc(brand)}`);
export const saveCalibration = (
  brand: string,
  code: string,
  lab: Lab,
): Promise<Thread> =>
  json(`/threads/${enc(brand)}/${enc(code)}/calibration`, {
    method: "PUT",
    body: JSON.stringify({ lab }),
  });
export const resetCalibration = (
  brand: string,
  code: string,
): Promise<Thread> =>
  json(`/threads/${enc(brand)}/${enc(code)}/calibration`, { method: "DELETE" });
export const calibrationFileUrl = "/api/threads/calibration.csv";
export const convertThread = (
  brand: string,
  code: string,
  to: string,
): Promise<Conversion[]> =>
  json(`/threads/convert?brand=${enc(brand)}&code=${enc(code)}&to=${enc(to)}`);
export const fetchStash = (): Promise<StashThread[]> => json("/stash");
export const saveStash = (
  brand: string,
  code: string,
  skeins: number,
): Promise<StashThread> =>
  json(`/stash/${enc(brand)}/${enc(code)}`, {
    method: "PUT",
    body: JSON.stringify({ skeins }),
  });
export const fetchShopping = (): Promise<Shopping> => json("/shopping");
