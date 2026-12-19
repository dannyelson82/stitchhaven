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
}

const STORAGE_KEY = "sh.chartPrefs";
const CHANGED_EVENT = "sh:chart-prefs";
const DEFAULTS: ChartPrefs = { markStyle: "fill", symbolsOnMarked: true };

export function readChartPrefs(): ChartPrefs {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw === null) return DEFAULTS;
    const parsed = JSON.parse(raw) as Partial<ChartPrefs>;
    return {
      markStyle: parsed.markStyle === "classic" ? "classic" : "fill",
      symbolsOnMarked: parsed.symbolsOnMarked !== false,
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
