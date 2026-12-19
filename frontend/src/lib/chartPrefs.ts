/**
 * StitchHaven (phase 0.2): how the chart looks, per device.
 *
 * Kept in localStorage like the theme choice (`lib/theme.tsx`); these are
 * display preferences, not data, so they don't need the server.
 */

import { useCallback, useEffect, useState } from "react";

export interface ChartPrefs {
  /** "fill": marked stitches get the thread colour (default). */
  markStyle: "fill" | "classic";
  /** Keep symbols visible on marked stitches. */
  symbolsOnMarked: boolean;
  /** Phase 0.4: centre lines (and diagonals) over the chart. */
  guides: "none" | "centre" | "centreDiagonal";
  /** Phase 0.4: colour of the every-10 lines; "" = theme default. */
  majorLineColour: string;
  /** Phase 0.4: small overview of the whole chart in a corner. */
  minimap: boolean;
}

const STORAGE_KEY = "sh.chartPrefs";
const CHANGED_EVENT = "sh:chart-prefs";
const DEFAULTS: ChartPrefs = {
  markStyle: "fill",
  symbolsOnMarked: true,
  guides: "none",
  majorLineColour: "",
  minimap: false,
};

export function readChartPrefs(): ChartPrefs {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw === null) return DEFAULTS;
    const parsed = JSON.parse(raw) as Partial<ChartPrefs>;
    return {
      markStyle: parsed.markStyle === "classic" ? "classic" : "fill",
      symbolsOnMarked: parsed.symbolsOnMarked !== false,
      guides:
        parsed.guides === "centre" || parsed.guides === "centreDiagonal" ? parsed.guides : "none",
      majorLineColour:
        typeof parsed.majorLineColour === "string" && /^#[0-9a-f]{6}$/i.test(parsed.majorLineColour)
          ? parsed.majorLineColour
          : "",
      minimap: parsed.minimap === true,
    };
  } catch {
    return DEFAULTS;
  }
}

export function useChartPrefs(): [ChartPrefs, (change: Partial<ChartPrefs>) => void] {
  const [prefs, setPrefs] = useState<ChartPrefs>(readChartPrefs);
  useEffect(() => {
    const onChange = (): void => setPrefs(readChartPrefs());
    window.addEventListener(CHANGED_EVENT, onChange);
    return () => window.removeEventListener(CHANGED_EVENT, onChange);
  }, []);
  const update = useCallback((change: Partial<ChartPrefs>) => {
    const next = { ...readChartPrefs(), ...change };
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      // Storage unavailable (private mode): the change lasts for this page.
    }
    setPrefs(next);
    window.dispatchEvent(new Event(CHANGED_EVENT));
  }, []);
  return [prefs, update];
}
