// StitchHaven (ADR 0023): the symbol gallery of a chart imported from a photo or scan.
// One row per palette row with sample squares from the picture, so two symbols read
// as one can be split, and one symbol read as two can be merged.
import { useCallback, useEffect, useState } from "react";

import { useT } from "../i18n";
import {
  apiFetch,
  errorFrom,
  translateApiError,
  type ApiImportJob,
  type ApiImportPaletteEntry,
} from "../lib/api";

interface Group {
  index: number;
  count: number;
  samples: string;
}

interface Groups {
  available: boolean;
  groups: Group[];
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(path, init);
  if (!response.ok) throw await errorFrom(response);
  return (await response.json()) as T;
}

export function ShPhotoGroups({
  jobId,
  palette,
  onJob,
}: {
  jobId: string;
  palette: readonly ApiImportPaletteEntry[];
  onJob: (job: ApiImportJob) => void;
}) {
  const t = useT();
  const base = `/api/imports/${encodeURIComponent(jobId)}/groups`;
  const [open, setOpen] = useState(false);
  const [groups, setGroups] = useState<Groups | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mergeInto, setMergeInto] = useState<Record<number, string>>({});

  const load = useCallback(async (): Promise<void> => {
    try {
      setGroups(await call<Groups>(base));
    } catch (caught) {
      setError(translateApiError(t, caught));
    }
  }, [base, t]);

  useEffect(() => {
    if (open) void load();
  }, [open, load]);

  const act = async (
    index: number,
    request: () => Promise<ApiImportJob>,
  ): Promise<void> => {
    setBusy(index);
    setError(null);
    try {
      onJob(await request());
      setMergeInto({});
      await load();
    } catch (caught) {
      setError(translateApiError(t, caught));
    } finally {
      setBusy(null);
    }
  };

  const label = (index: number): string => {
    const entry = palette[index - 1];
    if (entry === undefined) return String(index);
    // The thread, not the app's own symbol: the samples show the chart's symbol.
    return entry.code ? `${entry.code} · ${entry.name}` : entry.name;
  };

  return (
    <section
      className="card sh-pk-import"
      aria-labelledby="sh-photo-groups-title"
    >
      <button
        type="button"
        className="sh-pk-import-toggle"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <strong id="sh-photo-groups-title">{t("sh.photoGroups.title")}</strong>
        <span className="text-muted">{t("sh.photoGroups.hint")}</span>
      </button>
      {open && (
        <div className="sh-pk-import-body">
          {groups !== null && !groups.available && (
            <p className="text-muted" style={{ margin: 0 }}>
              {t("sh.photoGroups.unavailable")}
            </p>
          )}
          {error !== null && (
            <p className="sh-editor-error" role="alert">
              {error}
            </p>
          )}
          {groups?.available && (
            <ul className="sh-photo-groups">
              {groups.groups.map((group) => {
                const target = mergeInto[group.index] ?? "";
                return (
                  <li key={group.index} className="sh-photo-group">
                    <div className="sh-photo-group-head">
                      <strong>{label(group.index)}</strong>
                      <span className="text-muted">
                        {t("sh.photoGroups.count", { count: group.count })}
                      </span>
                    </div>
                    {group.samples !== "" && (
                      <img
                        className="sh-photo-group-samples"
                        src={group.samples}
                        alt={t("sh.photoGroups.samplesAlt", {
                          name: label(group.index),
                        })}
                      />
                    )}
                    <div className="sh-photo-group-actions">
                      <button
                        type="button"
                        className="btn btn-secondary"
                        disabled={busy !== null || group.count < 2}
                        onClick={() =>
                          void act(group.index, () =>
                            call<ApiImportJob>(`${base}/${group.index}/split`, {
                              method: "POST",
                            }),
                          )
                        }
                      >
                        {busy === group.index
                          ? t("sh.photoGroups.working")
                          : t("sh.photoGroups.split")}
                      </button>
                      <select
                        className="input"
                        aria-label={t("sh.photoGroups.mergeLabel", {
                          name: label(group.index),
                        })}
                        value={target}
                        onChange={(event) =>
                          setMergeInto({
                            ...mergeInto,
                            [group.index]: event.target.value,
                          })
                        }
                      >
                        <option value="">
                          {t("sh.photoGroups.mergeChoose")}
                        </option>
                        {groups.groups
                          .filter((other) => other.index !== group.index)
                          .map((other) => (
                            <option key={other.index} value={other.index}>
                              {label(other.index)}
                            </option>
                          ))}
                      </select>
                      <button
                        type="button"
                        className="btn btn-secondary"
                        disabled={busy !== null || target === ""}
                        onClick={() =>
                          void act(group.index, () =>
                            call<ApiImportJob>(`${base}/merge`, {
                              method: "POST",
                              headers: { "Content-Type": "application/json" },
                              body: JSON.stringify({
                                source: group.index,
                                into: Number(target),
                              }),
                            }),
                          )
                        }
                      >
                        {t("sh.photoGroups.merge")}
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
