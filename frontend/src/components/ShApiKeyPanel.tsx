// StitchHaven (ADR 0034): your own API key, for AI agents and scripts.
import { useEffect, useState } from "react";

import { useT } from "../i18n";
import { translateApiError } from "../lib/api";
import { authRequest } from "../lib/auth";

interface KeyInfo {
  exists: boolean;
  hint: string | null;
}

export function ShApiKeyPanel() {
  const t = useT();
  const [info, setInfo] = useState<KeyInfo | null>(null);
  const [fresh, setFresh] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = (): void => {
    authRequest<KeyInfo>("/auth/api-key")
      .then(setInfo)
      .catch((err: unknown) => setError(translateApiError(t, err)));
  };
  useEffect(load, []); // eslint-disable-line react-hooks/exhaustive-deps

  const create = async (): Promise<void> => {
    if (info?.exists && !window.confirm(t("sh.apiKey.replaceConfirm"))) return;
    setError(null);
    try {
      const made = await authRequest<{ api_key: string; hint: string }>(
        "/auth/api-key",
        {
          method: "POST",
        },
      );
      setFresh(made.api_key);
      setCopied(false);
      load();
    } catch (err) {
      setError(translateApiError(t, err));
    }
  };

  const remove = async (): Promise<void> => {
    if (!window.confirm(t("sh.apiKey.removeConfirm"))) return;
    setError(null);
    try {
      await authRequest<void>("/auth/api-key", { method: "DELETE" });
      setFresh(null);
      load();
    } catch (err) {
      setError(translateApiError(t, err));
    }
  };

  const copy = async (): Promise<void> => {
    if (fresh === null) return;
    try {
      await navigator.clipboard.writeText(fresh);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  return (
    <section className="panel" aria-labelledby="sh-api-key-title">
      <div>
        <div className="panel-title" id="sh-api-key-title">
          {t("sh.apiKey.title")}
        </div>
        <p className="text-muted" style={{ fontSize: 12, margin: "4px 0 0" }}>
          {t("sh.apiKey.hint")}
        </p>
      </div>
      {info !== null && (
        <p style={{ margin: 0 }}>
          {info.exists
            ? t("sh.apiKey.have", { hint: info.hint ?? "" })
            : t("sh.apiKey.none")}
        </p>
      )}
      {fresh !== null && (
        <div className="sh-api-key-new" role="status">
          <p style={{ margin: 0 }}>{t("sh.apiKey.showOnce")}</p>
          <code className="sh-api-key-value">{fresh}</code>
          <button
            type="button"
            className="btn btn-secondary"
            style={{ minHeight: 44 }}
            onClick={() => void copy()}
          >
            {copied ? t("sh.apiKey.copied") : t("sh.apiKey.copy")}
          </button>
        </div>
      )}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button
          type="button"
          className="btn btn-secondary"
          style={{ minHeight: 44 }}
          onClick={() => void create()}
        >
          {info?.exists ? t("sh.apiKey.replace") : t("sh.apiKey.create")}
        </button>
        {info?.exists && (
          <button
            type="button"
            className="btn btn-ghost"
            style={{ minHeight: 44 }}
            onClick={() => void remove()}
          >
            {t("sh.apiKey.remove")}
          </button>
        )}
      </div>
      {error !== null && (
        <p className="auth-error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
