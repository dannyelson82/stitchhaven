// StitchHaven (ADR 0026): local AI — the routes in backend/app/api/ai.py and the
// Create review in backend/app/api/create.py. AI answers are suggestions only.
import { apiFetch, errorFrom } from "./api";

export type AiProvider = "none" | "ollama" | "openai";

export interface AiStatus {
  enabled: boolean;
  provider: AiProvider;
  vision_model: string;
  ocr_model: string;
}

export interface AiSettings {
  provider: AiProvider;
  url: string;
  vision_model: string;
  ocr_model: string;
  allow_cloud: boolean;
}

export interface AiCheck {
  reachable: boolean;
  error: string | null;
  message: string | null;
  models: string[];
  missing: string[];
}

export type SuggestionArea =
  | "whole"
  | "top_left"
  | "top"
  | "top_right"
  | "left"
  | "centre"
  | "right"
  | "bottom_left"
  | "bottom"
  | "bottom_right";

export interface AiReview {
  source: string;
  model: string;
  seconds: number;
  cached: boolean;
  suggestions: { kind: string; area: SuggestionArea; text: string }[];
}

/** Like `json()`, but failures keep the server's error code (for translation). */
async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(`/api${path}`, {
    ...init,
    headers: { Accept: "application/json", "Content-Type": "application/json" },
  });
  if (!response.ok) throw await errorFrom(response);
  return (await response.json()) as T;
}

export const fetchAiStatus = (): Promise<AiStatus> => call("/ai/status");
export const fetchAiSettings = (): Promise<AiSettings> => call("/ai/settings");
export const saveAiSettings = (settings: AiSettings): Promise<AiSettings> =>
  call("/ai/settings", { method: "PUT", body: JSON.stringify(settings) });
export const checkAi = (): Promise<AiCheck> =>
  call("/ai/check", { method: "POST" });
export const pullModel = (model: string): Promise<unknown> =>
  call(`/ai/pull/${encodeURIComponent(model)}`, { method: "POST" });
export const testAi = (): Promise<AiReview> =>
  call("/ai/test", { method: "POST" });
export const reviewVersion = (
  designId: string,
  versionId: string,
  language: string,
): Promise<AiReview> =>
  call(`/create/designs/${designId}/versions/${versionId}/review`, {
    method: "POST",
    body: JSON.stringify({ language: language === "fr" ? "fr" : "en" }),
  });
