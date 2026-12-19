/**
 * StitchHaven (phase 0.2): top of the Stitch section (design "Home"):
 * title, sync status, help, the Continue card, and Add a chart / Create a
 * pattern. The inherited library list follows underneath (LibraryScreen).
 */

import { useMemo } from "react";

import { useT } from "../i18n";
import { countByColor, summarise } from "../pattern/counts";
import type { LibraryEntry } from "../screens/LibraryScreen";
import { PatternThumbnail } from "./PatternThumbnail";
import { HelpButton } from "./ShHelp";
import { CheckIcon } from "./ShIcons";
import { SettingsIcon } from "./Icons";
import { JUMP_TO_LAST_KEY } from "../lib/shComfort";

interface ShHomeTopProps {
  entries: readonly LibraryEntry[];
  loading: boolean;
  online: boolean;
  wide: boolean;
  onContinue: (patternId: string) => void;
  onAddChart: () => void;
  onCreate: () => void;
  onSettings: () => void;
  onHowItWorks: () => void;
}

export function ShHomeTop({
  entries,
  loading,
  online,
  wide,
  onContinue,
  onAddChart,
  onCreate,
  onSettings,
  onHowItWorks,
}: ShHomeTopProps) {
  const t = useT();

  // The most recently stitched chart that isn't finished.
  const current = useMemo(() => {
    const candidates = entries
      .map((entry) => ({ entry, totals: summarise(countByColor(entry.pattern, entry.progress)) }))
      .filter(({ totals }) => totals.percent < 100);
    candidates.sort((a, b) => a.entry.hoursAgo - b.entry.hoursAgo);
    return candidates[0];
  }, [entries]);

  return (
    <div className="screen" style={{ paddingBottom: 0, display: "flex", flexDirection: "column", gap: 18 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
        <h1 style={{ margin: 0, fontFamily: "var(--font-heading)", fontSize: 28 }}>{t("sh.home.title")}</h1>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <span className="sh-sync" data-state={online ? "online" : "offline"} role="status">
            {online && <CheckIcon size={14} />}
            {t(online ? "sh.home.synced" : "sh.home.offline")}
          </span>
          <HelpButton topic="home" onHowItWorks={onHowItWorks} />
          {!wide && (
            <button type="button" className="sh-icon-btn" onClick={onSettings} aria-label={t("nav.settings")}>
              <SettingsIcon size={20} />
            </button>
          )}
        </div>
      </div>

      {!loading && current !== undefined && (
        <div className="sh-continue">
          <div style={{ display: "flex", gap: 14, alignItems: "center" }}>
            <div style={{ width: 78, height: 78, borderRadius: 10, overflow: "hidden", flex: "none", background: "#1e2328" }}>
              <PatternThumbnail
                pattern={current.entry.pattern}
                progress={current.entry.progress}
                label={current.entry.pattern.name}
              />
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 4, minWidth: 0 }}>
              <div className="sh-continue-eyebrow">{t("sh.home.continue")}</div>
              <div className="sh-continue-title">{current.entry.pattern.name}</div>
              <div className="sh-continue-meta">
                {t("sh.home.continueMeta", {
                  percent: current.totals.percent,
                  left: current.totals.remaining.toLocaleString(),
                })}
              </div>
            </div>
          </div>
          <button type="button" className="sh-continue-btn" onClick={() => {
              // StitchHaven (phase 0.4): open at the last stitch.
              sessionStorage.setItem(JUMP_TO_LAST_KEY, current.entry.pattern.id);
              onContinue(current.entry.pattern.id);
            }}>
            {t("sh.home.continueCta")}
          </button>
        </div>
      )}

      <div className="sh-action-tiles">
        <button type="button" className="sh-action-tile" onClick={onAddChart}>
          <strong>{t("sh.home.addChart")}</strong>
          <span>{t("sh.home.addChartHint")}</span>
        </button>
        <button type="button" className="sh-action-tile" onClick={onCreate}>
          <strong>{t("sh.home.create")}</strong>
          <span>{t("sh.home.createHint")}</span>
        </button>
      </div>
    </div>
  );
}

/** Create and Threads before their phases (0.6 and 0.5). */
export function ShComingSoon({
  section,
  wide,
  onSettings,
}: {
  section: "create" | "threads";
  wide: boolean;
  onSettings: () => void;
}) {
  const t = useT();
  return (
    <div className="screen" style={{ maxWidth: 680 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, marginBottom: 16 }}>
        <h2 style={{ margin: 0 }}>{t(section === "create" ? "sh.create.title" : "sh.threads.title")}</h2>
        <div style={{ display: "flex", gap: 8 }}>
          <HelpButton topic={section} />
          {!wide && (
            <button type="button" className="sh-icon-btn" onClick={onSettings} aria-label={t("nav.settings")}>
              <SettingsIcon size={20} />
            </button>
          )}
        </div>
      </div>
      <div className="card" style={{ padding: 18, display: "grid", gap: 8 }}>
        <strong>{t("sh.soon.title")}</strong>
        <p className="text-muted" style={{ margin: 0, lineHeight: 1.5 }}>
          {t(section === "create" ? "sh.create.soon" : "sh.threads.soon")}
        </p>
      </div>
    </div>
  );
}
