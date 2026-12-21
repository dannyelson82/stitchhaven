/**
 * StitchHaven: Settings → AI, for admins (SPEC §6 rule 5, ADR 0026). Choose the AI
 * server and models, check the connection, download a missing model (Ollama) and test
 * on a sample. Everything works with AI off.
 */

import { useEffect, useState } from "react";

import { useT } from "../i18n";
import type { TranslationKey } from "../i18n/fr";
import { ApiError, translateApiError } from "../lib/api";
import {
  type AiCheck,
  type AiProvider,
  type AiReview,
  type AiSettings,
  checkAi,
  fetchAiSettings,
  pullModel,
  saveAiSettings,
  testAi,
} from "../lib/shAi";
import { ShAiSuggestions } from "./ShAiSuggestions";

const PROVIDERS: { id: AiProvider; label: TranslationKey }[] = [
  { id: "none", label: "sh.ai.providerNone" },
  { id: "ollama", label: "sh.ai.providerOllama" },
  { id: "openai", label: "sh.ai.providerOpenai" },
];

export function ShAiPanel() {
  const t = useT();
  const [settings, setSettings] = useState<AiSettings | null>(null);
  const [saved, setSaved] = useState<AiSettings | null>(null);
  const [check, setCheck] = useState<AiCheck | null>(null);
  const [sample, setSample] = useState<AiReview | null>(null);
  const [busy, setBusy] = useState<TranslationKey | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState<string[]>([]);

  useEffect(() => {
    // Admins only: anyone else gets 403, and the panel stays hidden.
    fetchAiSettings()
      .then((value) => {
        setSettings(value);
        setSaved(value);
      })
      .catch(() => setSettings(null));
  }, []);

  if (settings === null) return null;
  const changed = JSON.stringify(settings) !== JSON.stringify(saved);
  const on = settings.provider !== "none";

  const run = async (label: TranslationKey, action: () => Promise<void>) => {
    setBusy(label);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(translateApiError(t, err));
    } finally {
      setBusy(null);
    }
  };
  const set = (patch: Partial<AiSettings>) => {
    setSettings({ ...settings, ...patch });
    setCheck(null);
    setSample(null);
  };

  return (
    <section className="panel sh-ai-panel" aria-label={t("sh.ai.title")}>
      <div>
        <div className="panel-title">{t("sh.ai.title")}</div>
        <div className="text-muted" style={{ fontSize: 13 }}>
          {t("sh.ai.intro")}
        </div>
      </div>
      <div
        role="radiogroup"
        aria-label={t("sh.ai.provider")}
        style={{ display: "flex", gap: 8, flexWrap: "wrap" }}
      >
        {PROVIDERS.map((p) => (
          <button
            key={p.id}
            type="button"
            role="radio"
            aria-checked={settings.provider === p.id}
            className={
              settings.provider === p.id
                ? "btn btn-primary"
                : "btn btn-secondary"
            }
            style={{ minHeight: 44 }}
            onClick={() => set({ provider: p.id })}
          >
            {t(p.label)}
          </button>
        ))}
      </div>
      {on && (
        <>
          <label className="sh-create-field">
            {t("sh.ai.url")}
            <input
              className="input"
              inputMode="url"
              placeholder="http://your-server:11434"
              value={settings.url}
              onChange={(event) => set({ url: event.target.value.trim() })}
            />
          </label>
          <label className="sh-create-field">
            {t("sh.ai.visionModel")}
            <input
              className="input"
              value={settings.vision_model}
              onChange={(event) =>
                set({ vision_model: event.target.value.trim() })
              }
            />
          </label>
          <label className="sh-create-field">
            {t("sh.ai.ocrModel")}
            <input
              className="input"
              value={settings.ocr_model}
              onChange={(event) =>
                set({ ocr_model: event.target.value.trim() })
              }
            />
          </label>
          <label className="sh-create-switch">
            <span>
              {t("sh.ai.allowCloud")}
              <br />
              <span className="text-muted" style={{ fontSize: 13 }}>
                {t("sh.ai.allowCloudHint")}
              </span>
            </span>
            <input
              type="checkbox"
              role="switch"
              checked={settings.allow_cloud}
              onChange={(event) => set({ allow_cloud: event.target.checked })}
            />
          </label>
        </>
      )}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button
          type="button"
          className="btn btn-primary"
          style={{ minHeight: 44 }}
          disabled={!changed || busy !== null}
          onClick={() =>
            void run("sh.ai.saving", async () => {
              const value = await saveAiSettings(settings);
              setSettings(value);
              setSaved(value);
            })
          }
        >
          {t("sh.ai.save")}
        </button>
        {on && (
          <>
            <button
              type="button"
              className="btn btn-secondary"
              style={{ minHeight: 44 }}
              disabled={changed || busy !== null}
              onClick={() =>
                void run("sh.ai.checking", async () =>
                  setCheck(await checkAi()),
                )
              }
            >
              {t("sh.ai.check")}
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              style={{ minHeight: 44 }}
              disabled={changed || busy !== null}
              onClick={() =>
                void run("sh.ai.testing", async () => setSample(await testAi()))
              }
            >
              {t("sh.ai.test")}
            </button>
          </>
        )}
      </div>
      {changed && on && (
        <p className="text-muted" style={{ margin: 0, fontSize: 13 }}>
          {t("sh.ai.saveFirst")}
        </p>
      )}
      {busy !== null && (
        <p
          role="status"
          className="text-muted"
          style={{ margin: 0, fontSize: 13 }}
        >
          {t(busy)}
        </p>
      )}
      {error !== null && (
        <p className="auth-error" role="alert">
          {error}
        </p>
      )}
      {check !== null && (
        <div role="status" style={{ display: "grid", gap: 6, fontSize: 14 }}>
          {check.reachable ? (
            <>
              <strong>
                {t("sh.ai.reachable", { count: check.models.length })}
              </strong>
              {check.missing.length === 0 && (
                <span>{t("sh.ai.modelsReady")}</span>
              )}
              {check.missing.map((model) => (
                <div
                  key={model}
                  style={{
                    display: "flex",
                    gap: 8,
                    alignItems: "center",
                    flexWrap: "wrap",
                  }}
                >
                  <span style={{ color: "var(--color-warning, #7a3e0e)" }}>
                    {t("sh.ai.missing", { model })}
                  </span>
                  {settings.provider === "ollama" && (
                    <button
                      type="button"
                      className="btn btn-secondary"
                      style={{ minHeight: 36 }}
                      disabled={downloading.includes(model)}
                      onClick={() =>
                        void run("sh.ai.checking", async () => {
                          await pullModel(model);
                          setDownloading([...downloading, model]);
                        })
                      }
                    >
                      {downloading.includes(model)
                        ? t("sh.ai.downloading")
                        : t("sh.ai.download")}
                    </button>
                  )}
                </div>
              ))}
            </>
          ) : (
            <span className="auth-error">
              {t("sh.ai.unreachable")}{" "}
              {check.error !== null &&
                translateApiError(t, new ApiError(0, check.error))}
            </span>
          )}
        </div>
      )}
      {sample !== null && <ShAiSuggestions review={sample} />}
    </section>
  );
}
