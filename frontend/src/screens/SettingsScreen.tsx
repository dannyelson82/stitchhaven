import { useEffect, useRef, useState, type ChangeEvent } from "react";

import { AccountPanel } from "../components/AccountPanel";
import { HelpButton } from "../components/ShHelp";
import { LANGUAGES, useI18n, type Language } from "../i18n";
import {
  backupExportUrl,
  deleteRecipe,
  fetchAutoBackupSetting,
  listRecipes,
  restoreBackup,
  setAutoBackupSetting,
  translateApiError,
  type ApiRecipe,
} from "../lib/api";
import { clearOfflineCache } from "../lib/db";
import { useTheme, type ThemeChoice } from "../lib/theme";
import { useChartPrefs } from "../lib/chartPrefs";
import { useWakeLock } from "../lib/wakeLock";
import { ShStitchingDay } from "../components/ShStitchingDay";
import { ShSymbolsPanel } from "../components/ShSymbolsPanel";
import { ShAiPanel } from "../components/ShAiPanel";

/** An empty backup document: reuses exactly the restore mechanism
 * (`app/backup.py::restore_backup`, full replacement) to "clear all data",
 * rather than duplicating a separate server-side deletion logic for the same
 * result. */
const EMPTY_BACKUP_DOCUMENT = JSON.stringify({
  format: "csh-backup",
  format_version: 1,
  generated_at: new Date(0).toISOString(),
  patterns: [],
  recipes: [],
});

const LANGUAGE_LABELS: Record<Language, string> = { fr: "Français", en: "English" };

interface SettingsScreenProps {
  version: string;
}

function Switch({
  checked,
  onChange,
  label,
  disabled = false,
}: {
  checked: boolean;
  onChange: (value: boolean) => void;
  label: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      className="switch"
      disabled={disabled}
      onClick={() => onChange(!checked)}
    >
      <span />
    </button>
  );
}

export function SettingsScreen({ version }: SettingsScreenProps) {
  const { t, language, setLanguage } = useI18n();
  const { choice, setChoice } = useTheme();
  const wakeLock = useWakeLock();

  // Still a local setting: it will become a server preference when a real
  // need to have it influence extraction/import arises.

  // Daily automatic backup (Lot 8): a server setting (`AppMeta`,
  // `app/auto_backup.py`), not a browser-local preference — it must apply
  // even if nobody opens the application that day.
  const [autoBackup, setAutoBackupState] = useState(true);
  // StitchHaven: greyed out until the server's real value arrives, so the switch never
  // shows (or flips from) a guessed state.
  const [autoBackupLoaded, setAutoBackupLoaded] = useState(false);
  const [autoBackupError, setAutoBackupError] = useState(false);
  const [dataBusy, setDataBusy] = useState(false);
  const [dataMessage, setDataMessage] = useState<string | null>(null);
  const restoreInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    void fetchAutoBackupSetting(controller.signal)
      .then((setting) => {
        setAutoBackupState(setting.enabled);
        setAutoBackupLoaded(true);
      })
      .catch((error: unknown) => {
        // An `AbortError` comes from our own cleanup (unmount, or StrictMode's
        // double mount in development) — never a real network failure, so
        // never shown as such (same guard as `useServerHealth` below).
        if (error instanceof DOMException && error.name === "AbortError") return;
        setAutoBackupError(true);
      });
    return () => controller.abort();
  }, []);

  const toggleAutoBackup = (value: boolean): void => {
    setAutoBackupState(value); // optimistic: reflects the tap immediately.
    setAutoBackupError(false);
    void setAutoBackupSetting(value).catch(() => {
      setAutoBackupState(!value); // revert if the server is unreachable.
      setAutoBackupError(true);
    });
  };

  const reloadAfterDataChange = (): void => {
    void clearOfflineCache().finally(() => window.location.reload());
  };

  const pickRestoreFile = (): void => restoreInputRef.current?.click();

  const handleRestoreFile = (event: ChangeEvent<HTMLInputElement>): void => {
    const file = event.target.files?.[0];
    event.target.value = ""; // allows picking the same file again afterwards.
    if (!file) return;
    if (!window.confirm(t("settings.data.restore.confirm"))) return;

    setDataBusy(true);
    setDataMessage(null);
    void file
      .text()
      .then((text) => {
        JSON.parse(text); // local validation: a clear message before the network round trip.
        return restoreBackup(text);
      })
      .then((summary) => {
        setDataMessage(
          t("settings.data.restore.success", {
            patterns: summary.patterns_count,
            recipes: summary.recipes_count,
          }),
        );
        reloadAfterDataChange();
      })
      .catch((error: unknown) => {
        const message =
          error instanceof SyntaxError
            ? t("settings.data.restore.invalidFile")
            : translateApiError(t, error);
        setDataMessage(t("settings.data.restore.error", { message }));
        setDataBusy(false);
      });
  };

  const eraseAllData = (): void => {
    if (!window.confirm(t("settings.data.erase.confirm"))) return;

    setDataBusy(true);
    setDataMessage(null);
    void restoreBackup(EMPTY_BACKUP_DOCUMENT)
      .then(() => {
        setDataMessage(t("settings.data.erase.done"));
        reloadAfterDataChange();
      })
      .catch((error: unknown) => {
        setDataMessage(t("settings.data.restore.error", { message: translateApiError(t, error) }));
        setDataBusy(false);
      });
  };

  const [recipes, setRecipes] = useState<ApiRecipe[]>([]);

  useEffect(() => {
    const controller = new AbortController();
    void listRecipes(controller.signal)
      .then(setRecipes)
      .catch(() => undefined);
    return () => controller.abort();
  }, []);

  const removeRecipe = (recipeId: string): void => {
    setRecipes((current) => current.filter((recipe) => recipe.id !== recipeId));
    void deleteRecipe(recipeId).catch(() => undefined);
  };

  const [chartPrefs, setChartPrefs] = useChartPrefs();
  const themeChoices: Array<{ value: ThemeChoice; label: string }> = [
    { value: "light", label: t("settings.theme.light") },
    { value: "dark", label: t("settings.theme.dark") },
    { value: "system", label: t("settings.theme.system") },
  ];

  return (
    <div className="screen">
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, marginBottom: 18 }}>
        <h2 style={{ margin: 0 }}>{t("settings.title")}</h2>
        <HelpButton topic="settings" />
      </div>

      <div style={{ maxWidth: 620, display: "flex", flexDirection: "column", gap: 14 }}>
        <AccountPanel />
        <section className="panel">
          <div>
            <div className="panel-title">{t("settings.theme")}</div>
            <div className="text-muted" style={{ fontSize: 12 }}>
              {t("settings.theme.hint")}
            </div>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {themeChoices.map((item) => (
              <button
                key={item.value}
                type="button"
                className={choice === item.value ? "btn btn-primary" : "btn btn-secondary"}
                style={{ minHeight: 44, padding: "0 18px", fontSize: 14 }}
                aria-pressed={choice === item.value}
                onClick={() => setChoice(item.value)}
              >
                {item.label}
              </button>
            ))}
          </div>
          {wakeLock.supported && (
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: 12,
                minHeight: 48,
                fontSize: 14,
              }}
            >
              <span>{t("settings.keepAwake")}</span>
              <Switch
                checked={wakeLock.enabled}
                onChange={wakeLock.setEnabled}
                label={t("settings.keepAwake")}
              />
            </div>
          )}
        </section>

        {/* StitchHaven (phase 0.4). */}
        <ShStitchingDay />

        {/* StitchHaven (phase 0.2, addendum §1 rule 3). */}
        <section className="panel">
          <div className="panel-title">{t("sh.settings.chart")}</div>
          <div className="text-muted" style={{ fontSize: 13 }}>{t("sh.settings.markStyle")}</div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {(["fill", "classic"] as const).map((style) => (
              <button
                key={style}
                type="button"
                className={chartPrefs.markStyle === style ? "btn btn-primary" : "btn btn-secondary"}
                style={{ minHeight: 44, padding: "0 18px", fontSize: 14 }}
                aria-pressed={chartPrefs.markStyle === style}
                onClick={() => setChartPrefs({ markStyle: style })}
              >
                {t(style === "fill" ? "sh.settings.markFill" : "sh.settings.markClassic")}
              </button>
            ))}
          </div>
          <div className="text-muted" style={{ fontSize: 13 }}>{t("sh.settings.guides")}</div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {(["none", "centre", "centreDiagonal"] as const).map((guides) => (
              <button
                key={guides}
                type="button"
                className={chartPrefs.guides === guides ? "btn btn-primary" : "btn btn-secondary"}
                style={{ minHeight: 44, padding: "0 14px", fontSize: 14 }}
                aria-pressed={chartPrefs.guides === guides}
                onClick={() => setChartPrefs({ guides })}
              >
                {t(
                  guides === "none"
                    ? "sh.settings.guidesNone"
                    : guides === "centre"
                      ? "sh.settings.guidesCentre"
                      : "sh.settings.guidesDiagonal",
                )}
              </button>
            ))}
          </div>
          <div className="text-muted" style={{ fontSize: 13 }}>{t("sh.settings.majorLines")}</div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            {["", "#c0392b", "#1f5fbf", "#1c2024"].map((colour) => (
              <button
                key={colour || "default"}
                type="button"
                className={chartPrefs.majorLineColour === colour ? "btn btn-primary" : "btn btn-secondary"}
                style={{ minHeight: 44, minWidth: 44, padding: "0 12px", fontSize: 14 }}
                aria-pressed={chartPrefs.majorLineColour === colour}
                aria-label={colour === "" ? t("sh.settings.majorLinesDefault") : colour}
                onClick={() => setChartPrefs({ majorLineColour: colour })}
              >
                {colour === "" ? (
                  t("sh.settings.majorLinesDefault")
                ) : (
                  <span style={{ display: "block", width: 20, height: 4, background: colour }} />
                )}
              </button>
            ))}
          </div>
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 12,
              minHeight: 48,
              fontSize: 14,
            }}
          >
            <span>{t("sh.settings.minimap")}</span>
            <Switch
              checked={chartPrefs.minimap}
              onChange={(value: boolean) => setChartPrefs({ minimap: value })}
              label={t("sh.settings.minimap")}
            />
          </div>
          {chartPrefs.markStyle === "fill" && (
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: 12,
                minHeight: 48,
                fontSize: 14,
              }}
            >
              <span>{t("sh.settings.symbolsOnMarked")}</span>
              <Switch
                checked={chartPrefs.symbolsOnMarked}
                onChange={(value: boolean) => setChartPrefs({ symbolsOnMarked: value })}
                label={t("sh.settings.symbolsOnMarked")}
              />
            </div>
          )}
        </section>

        {/* StitchHaven (phase 0.7) */}
        <ShSymbolsPanel />

        {/* StitchHaven (ADR 0026): local AI, admins only. */}
        <ShAiPanel />

        <section className="panel">
          <div>
            <div className="panel-title">{t("settings.language")}</div>
            <div className="text-muted" style={{ fontSize: 12 }}>
              {t("settings.language.hint")}
            </div>
          </div>
          <div className="seg" style={{ alignSelf: "flex-start" }}>
            {LANGUAGES.map((item) => (
              <button
                key={item}
                type="button"
                aria-pressed={language === item}
                onClick={() => setLanguage(item)}
              >
                {LANGUAGE_LABELS[item]}
              </button>
            ))}
          </div>
        </section>

        <section className="panel">
          <div>
            <div className="panel-title">{t("settings.data")}</div>
          </div>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <a
              className="btn btn-secondary"
              style={{ minHeight: 48, padding: "0 18px" }}
              href={backupExportUrl()}
            >
              {t("settings.data.export")}
            </a>
            <button
              type="button"
              className="btn btn-secondary"
              style={{ minHeight: 48, padding: "0 18px" }}
              disabled={dataBusy}
              onClick={pickRestoreFile}
            >
              {t("settings.data.restore")}
            </button>
            <input
              ref={restoreInputRef}
              type="file"
              accept="application/json"
              hidden
              onChange={handleRestoreFile}
            />
          </div>
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 12,
              minHeight: 48,
              fontSize: 14,
            }}
          >
            <span>{t("settings.data.autoBackup")}</span>
            <Switch
              checked={autoBackup}
              onChange={toggleAutoBackup}
              label={t("settings.data.autoBackup")}
              disabled={!autoBackupLoaded}
            />
          </div>
          {autoBackupError && (
            <div className="text-muted" style={{ fontSize: 12 }}>
              {t("settings.data.autoBackup.error")}
            </div>
          )}
          {dataMessage && (
            <div className="text-muted" style={{ fontSize: 13 }}>
              {dataMessage}
            </div>
          )}
          <button
            type="button"
            className="btn btn-ghost"
            style={{ alignSelf: "flex-start", minHeight: 44, color: "var(--color-accent-700)" }}
            disabled={dataBusy}
            onClick={eraseAllData}
          >
            {t("settings.data.erase")}
          </button>
        </section>

        <section className="panel">
          <div>
            <div className="panel-title">{t("settings.recipes")}</div>
            <div className="text-muted" style={{ fontSize: 12 }}>
              {t("settings.recipes.hint")}
            </div>
          </div>
          {recipes.length === 0 ? (
            <div className="text-muted" style={{ fontSize: 13 }}>
              {t("settings.recipes.empty")}
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {recipes.map((recipe) => (
                <div
                  key={recipe.id}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 12,
                    padding: "10px 14px",
                    borderRadius: 16,
                    background: "var(--color-surface)",
                  }}
                >
                  <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
                    <span style={{ fontSize: 14 }}>{recipe.label}</span>
                    <span className="text-muted" style={{ fontSize: 11 }}>
                      {t("settings.recipes.usage", { count: recipe.usage_count })}
                    </span>
                  </div>
                  <button
                    type="button"
                    className="btn btn-ghost"
                    style={{ minHeight: 40, color: "var(--color-accent-700)" }}
                    onClick={() => removeRecipe(recipe.id)}
                  >
                    {t("settings.recipes.delete")}
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>

        <div
          className="text-muted"
          style={{
            padding: 18,
            borderRadius: 24,
            border: "1px solid var(--color-divider)",
            fontSize: 12,
            lineHeight: 1.6,
          }}
        >
          {t("settings.about", { version })}
        </div>
      </div>
    </div>
  );
}
