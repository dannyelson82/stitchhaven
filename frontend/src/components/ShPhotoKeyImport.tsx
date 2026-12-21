// StitchHaven (ADR 0022): for a chart imported from a photo or scan, read its key from
// other photos (the key printed on another page) and fill in the thread numbers that
// are still empty. Numbers already typed are kept.
import { useState } from "react";

import { useT } from "../i18n";
import {
  apiFetch,
  errorFrom,
  fetchImport,
  translateApiError,
  type ApiImportJob,
} from "../lib/api";

interface Answer {
  photos: number;
  filled: number;
  still_empty: number;
}

async function send(jobId: string, photos: File[]): Promise<Answer> {
  const body = new FormData();
  for (const photo of photos) body.append("photos", photo);
  const response = await apiFetch(
    `/api/imports/${encodeURIComponent(jobId)}/key`,
    {
      method: "POST",
      body,
    },
  );
  if (!response.ok) throw await errorFrom(response);
  return (await response.json()) as Answer;
}

export function ShPhotoKeyImport({
  jobId,
  missing,
  onJob,
}: {
  jobId: string;
  /** Symbols that still have no thread number. */
  missing: number;
  onJob: (job: ApiImportJob) => void;
}) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [photos, setPhotos] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [answer, setAnswer] = useState<Answer | null>(null);

  const read = async (): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      setAnswer(await send(jobId, photos));
      onJob(await fetchImport(jobId));
    } catch (caught) {
      setError(translateApiError(t, caught));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card sh-pk-import" aria-labelledby="sh-photo-key-title">
      <button
        type="button"
        className="sh-pk-import-toggle"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <strong id="sh-photo-key-title">{t("sh.photoKey.title")}</strong>
        <span className="text-muted">
          {missing > 0
            ? t("sh.photoKey.hint", { count: missing })
            : t("sh.photoKey.allNamed")}
        </span>
      </button>
      {open && (
        <div className="sh-pk-import-body">
          <label
            className="btn btn-secondary"
            style={{ alignSelf: "flex-start" }}
          >
            {photos.length === 0
              ? t("sh.photoKey.choose")
              : t("sh.photoKey.chosen", { count: photos.length })}
            <input
              type="file"
              accept="image/png,image/jpeg"
              multiple
              hidden
              onChange={(event) =>
                setPhotos(Array.from(event.target.files ?? []))
              }
            />
          </label>
          <button
            type="button"
            className="btn btn-primary"
            style={{ alignSelf: "flex-start" }}
            disabled={busy || photos.length === 0}
            onClick={() => void read()}
          >
            {busy ? t("sh.photoKey.reading") : t("sh.photoKey.read")}
          </button>
          {error !== null && (
            <p className="sh-editor-error" role="alert">
              {error}
            </p>
          )}
          {answer !== null && (
            <p
              className="sh-pk-import-result"
              role="status"
              style={{ margin: 0 }}
            >
              {answer.filled === 0
                ? t("sh.photoKey.none")
                : answer.still_empty === 0
                  ? t("sh.photoKey.filledAll", { filled: answer.filled })
                  : t("sh.photoKey.filled", {
                      filled: answer.filled,
                      empty: answer.still_empty,
                    })}
            </p>
          )}
        </div>
      )}
    </section>
  );
}
