// StitchHaven (ADR 0018): bring a chart's Pattern Keeper progress and thread swaps into
// the import. Asks for Pattern Keeper's progress file and screenshots of its thread
// list, then shows the swaps found; the palette below updates with them.
import { useState } from "react";

import { useT } from "../i18n";
import {
  apiFetch,
  errorFrom,
  fetchImport,
  translateApiError,
  type ApiImportJob,
  type ApiImportPaletteEntry,
} from "../lib/api";

interface ThreadMatch {
  index: number;
  chart_code: string;
  app_code: string | null;
  status: "same" | "swap" | "check" | "missing";
  name: string | null;
}

interface Answer {
  done: number;
  unmarked: number;
  first_stitched: string | null;
  last_stitched: string | null;
  other_parts: boolean;
  screenshots: number;
  rows_read: number;
  threads: ThreadMatch[];
}

async function send(jobId: string, progress: File, screenshots: File[]): Promise<Answer> {
  const body = new FormData();
  body.append("progress", progress);
  for (const shot of screenshots) body.append("screenshots", shot);
  const response = await apiFetch(`/api/imports/${encodeURIComponent(jobId)}/pattern-keeper`, {
    method: "POST",
    body,
  });
  if (!response.ok) throw await errorFrom(response);
  return (await response.json()) as Answer;
}

export function ShPatternKeeperImport({
  jobId,
  palette,
  onJob,
  onPalette,
}: {
  jobId: string;
  palette: readonly ApiImportPaletteEntry[];
  onJob: (job: ApiImportJob) => void;
  onPalette: (palette: ApiImportPaletteEntry[]) => void;
}) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [progress, setProgress] = useState<File | null>(null);
  const [screenshots, setScreenshots] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [answer, setAnswer] = useState<Answer | null>(null);

  const bringAcross = async (): Promise<void> => {
    if (progress === null) return;
    setBusy(true);
    setError(null);
    try {
      const result = await send(jobId, progress, screenshots);
      setAnswer(result);
      onJob(await fetchImport(jobId));
    } catch (caught) {
      setError(translateApiError(t, caught));
    } finally {
      setBusy(false);
    }
  };

  const keepChartThread = (index: number): void => {
    onPalette(
      palette.map((entry, i) => {
        if (i !== index - 1 || !entry.replaces) return entry;
        const { code, name, rgb_hex } = entry.replaces;
        return { ...entry, code, name, rgb_hex, replaces: null };
      }),
    );
  };

  const swaps = answer?.threads.filter((m) => m.status === "swap" || m.status === "check") ?? [];
  const missing = answer?.threads.filter((m) => m.status === "missing") ?? [];

  return (
    <section className="card sh-pk-import" aria-labelledby="sh-pk-import-title">
      <button
        type="button"
        className="sh-pk-import-toggle"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <strong id="sh-pk-import-title">{t("sh.pkImport.title")}</strong>
        <span className="text-muted">{t("sh.pkImport.hint")}</span>
      </button>
      {open && (
        <div className="sh-pk-import-body">
          <ol className="sh-pk-import-steps">
            <li>
              <span>{t("sh.pkImport.progressStep")}</span>
              <label className="btn btn-secondary">
                {progress === null ? t("sh.pkImport.chooseProgress") : progress.name}
                <input
                  type="file"
                  hidden
                  onChange={(event) => setProgress(event.target.files?.[0] ?? null)}
                />
              </label>
            </li>
            <li>
              <span>{t("sh.pkImport.screenshotsStep")}</span>
              <label className="btn btn-secondary">
                {screenshots.length === 0
                  ? t("sh.pkImport.chooseScreenshots")
                  : t("sh.pkImport.screenshotsChosen", { count: screenshots.length })}
                <input
                  type="file"
                  accept="image/*"
                  multiple
                  hidden
                  onChange={(event) => setScreenshots(Array.from(event.target.files ?? []))}
                />
              </label>
            </li>
          </ol>
          {screenshots.length === 0 && progress !== null && (
            <p className="text-muted" style={{ fontSize: 13, margin: 0 }}>
              {t("sh.pkImport.noScreenshots")}
            </p>
          )}
          <button
            type="button"
            className="btn btn-primary"
            style={{ alignSelf: "flex-start" }}
            disabled={busy || progress === null}
            onClick={() => void bringAcross()}
          >
            {busy ? t("sh.pkImport.reading") : t("sh.pkImport.bring")}
          </button>
          {error !== null && (
            <p className="sh-editor-error" role="alert">
              {error}
            </p>
          )}
          {answer !== null && (
            <div className="sh-pk-import-result" role="status">
              <p style={{ margin: 0 }}>{t("sh.pkImport.done", { count: answer.done })}</p>
              {answer.first_stitched !== null && answer.last_stitched !== null && (
                <p className="text-muted" style={{ fontSize: 13, margin: 0 }}>
                  {t("sh.progressImport.fileDates", {
                    first: answer.first_stitched,
                    last: answer.last_stitched,
                  })}
                </p>
              )}
              {answer.other_parts && (
                <p className="text-muted" style={{ fontSize: 13, margin: 0 }}>
                  {t("sh.progressImport.fileOtherParts")}
                </p>
              )}
              {answer.screenshots > 0 && (
                <p style={{ margin: 0 }}>
                  {swaps.length === 0
                    ? t("sh.pkImport.noSwaps")
                    : t("sh.pkImport.swapsFound", { count: swaps.length })}
                </p>
              )}
              {swaps.length > 0 && (
                <ul className="sh-pk-import-swaps">
                  {swaps.map((match) => {
                    const entry = palette[match.index - 1];
                    const kept = entry !== undefined && !entry.replaces;
                    return (
                      <li key={match.index}>
                        <span>
                          {t("sh.pkImport.swap", { from: match.chart_code, to: match.app_code ?? "" })}
                          {match.name ? ` · ${match.name}` : ""}
                        </span>
                        {match.status === "check" && !kept && (
                          <span className="tag tag-accent-2">{t("sh.pkImport.check")}</span>
                        )}
                        {kept ? (
                          <span className="text-muted">{t("sh.pkImport.kept", { code: match.chart_code })}</span>
                        ) : (
                          <button type="button" className="btn btn-ghost" onClick={() => keepChartThread(match.index)}>
                            {t("sh.pkImport.keepChart", { code: match.chart_code })}
                          </button>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
              {answer.screenshots > 0 && missing.length > 0 && (
                <p className="text-muted" style={{ fontSize: 13, margin: 0 }}>
                  {t("sh.pkImport.missing", { codes: missing.map((m) => m.chart_code).join(", ") })}
                </p>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
