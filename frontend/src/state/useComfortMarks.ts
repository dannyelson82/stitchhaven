// StitchHaven (phase 0.4): parked threads and unpick flags for the open chart.
// Polled every few seconds while the page is visible, so marks made on the
// iPhone show up on the iPad (Done-when: "within a few seconds").
import { useCallback, useEffect, useRef, useState } from "react";

import {
  addParking,
  addUnpick,
  fetchParking,
  fetchUnpick,
  removeParking,
  removeUnpick,
  type Corner,
  type ParkingMark,
  type UnpickFlag,
} from "../lib/shComfort";

export const COMFORT_POLL_MS = 3000;

export interface ComfortMarks {
  parking: ParkingMark[];
  unpick: UnpickFlag[];
  park: (
    paletteIndex: number,
    row: number,
    col: number,
    corner: Corner,
  ) => Promise<void>;
  unpark: (markId: string) => Promise<void>;
  flag: (index: number) => Promise<void>;
  clearFlag: (flagId: string) => Promise<void>;
}

export function useComfortMarks(patternId: string | null): ComfortMarks {
  const [parking, setParking] = useState<ParkingMark[]>([]);
  const [unpick, setUnpick] = useState<UnpickFlag[]>([]);
  const idRef = useRef(patternId);
  idRef.current = patternId;

  const reload = useCallback(async () => {
    const id = idRef.current;
    if (id === null) return;
    try {
      const [marks, flags] = await Promise.all([
        fetchParking(id),
        fetchUnpick(id),
      ]);
      if (idRef.current !== id) return;
      setParking(marks);
      setUnpick(flags);
    } catch {
      // Offline or signed out: keep what we have.
    }
  }, []);

  useEffect(() => {
    setParking([]);
    setUnpick([]);
    void reload();
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") void reload();
    }, COMFORT_POLL_MS);
    const onVisible = (): void => {
      if (document.visibilityState === "visible") void reload();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [patternId, reload]);

  const run = useCallback(
    async (action: (id: string) => Promise<unknown>) => {
      const id = idRef.current;
      if (id === null) return;
      await action(id);
      await reload();
    },
    [reload],
  );

  return {
    parking,
    unpick,
    park: (paletteIndex, row, col, corner) =>
      run((id) =>
        addParking(id, { palette_index: paletteIndex, row, col, corner }),
      ),
    unpark: (markId) => run((id) => removeParking(id, markId)),
    flag: (index) => run((id) => addUnpick(id, { layer: "full", index })),
    clearFlag: (flagId) => run((id) => removeUnpick(id, flagId)),
  };
}
