// StitchHaven (ADR 0033): charts found in the watch folder, waiting to be checked.
import { useCallback, useEffect, useState } from "react";

import { useT } from "../i18n";
import { translateApiError } from "../lib/api";
import { fetchAuthState } from "../lib/auth";
import {
  fetchWatchFolder,
  lookInWatchFolder,
  removeFromWatchList,
  type WatchFolderState,
} from "../lib/shWatch";

interface Props {
  /** Open a waiting chart in the import steps. */
  onOpen: (jobId: string, file: string) => void;
}

export function ShWatchFolder({ onOpen }: Props) {
  const t = useT();
  const [state, setState] = useState<WatchFolderState | null>(null);
  const [admin, setAdmin] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setState(await fetchWatchFolder());
    } catch {
      setState(null);
    }
  }, []);

  useEffect(() => {
    void refresh();
    void fetchAuthState()
      .then((auth) => setAdmin(auth.is_admin === true))
      .catch(() => undefined);
  }, [refresh]);

  // While a chart is being read (or a look is running), check again every few seconds.
  const pending =
    state !== null && (state.looking || state.waiting.some((w) => w.reading));
  useEffect(() => {
    if (!pending) return;
    const timer = setInterval(() => void refresh(), 3000);
    return () => clearInterval(timer);
  }, [pending, refresh]);

  if (state === null || !state.available) return null;

  const look = async (): Promise<void> => {
    setBusy(true);
    setMessage(null);
    try {
      const { found } = await lookInWatchFolder();
      setMessage(t("sh.watch.found", { count: found }));
      await refresh();
    } catch (error) {
      setMessage(translateApiError(t, error));
    } finally {
      setBusy(false);
    }
  };

  const remove = async (jobId: string): Promise<void> => {
    try {
      await removeFromWatchList(jobId);
      await refresh();
    } catch (error) {
      setMessage(translateApiError(t, error));
    }
  };

  return (
    <section className="card sh-watch" aria-labelledby="sh-watch-title">
      <div className="sh-watch-head">
        <h4 id="sh-watch-title" style={{ margin: 0 }}>
          {t("sh.watch.title")}
        </h4>
        {admin && (
          <button
            type="button"
            className="btn btn-secondary"
            style={{ minHeight: 44 }}
            disabled={busy || state.looking}
            onClick={() => void look()}
          >
            {busy || state.looking
              ? t("sh.watch.looking")
              : t("sh.watch.lookNow")}
          </button>
        )}
      </div>
      <p className="text-muted" style={{ margin: 0, fontSize: 13 }}>
        {t("sh.watch.hint", { minutes: state.interval_minutes })}
      </p>
      {message !== null && (
        <p className="tag" role="status" style={{ margin: 0 }}>
          {message}
        </p>
      )}
      {state.waiting.length === 0 ? (
        <p style={{ margin: 0 }}>{t("sh.watch.none")}</p>
      ) : (
        <ul className="sh-watch-list">
          {state.waiting.map((item) => (
            <li key={item.job_id}>
              <span className="sh-watch-file">{item.file}</span>
              {item.reading ? (
                <span className="text-muted">{t("sh.watch.reading")}</span>
              ) : (
                <button
                  type="button"
                  className="btn btn-primary"
                  style={{ minHeight: 44 }}
                  onClick={() => onOpen(item.job_id, item.file)}
                >
                  {t("sh.watch.check")}
                </button>
              )}
              <button
                type="button"
                className="btn btn-ghost"
                style={{ minHeight: 44 }}
                aria-label={t("sh.watch.removeNamed", { file: item.file })}
                onClick={() => void remove(item.job_id)}
              >
                {t("sh.watch.remove")}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
