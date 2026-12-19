// StitchHaven (phase 0.4): Settings → Stitching day (day ends at, time zone,
// streak). Saved on the server so every device agrees on "today".
import { useEffect, useState } from "react";

import { useT } from "../i18n";
import {
  browserTimeZone,
  fetchSettings,
  saveSettings,
  type UserSettings,
} from "../lib/shComfort";

const TIMES = [
  "00:00",
  "00:30",
  "01:00",
  "01:30",
  "02:00",
  "02:30",
  "03:00",
  "03:30",
  "04:00",
  "04:30",
  "05:00",
  "05:30",
  "06:00",
];

export function ShStitchingDay() {
  const t = useT();
  const [settings, setSettings] = useState<UserSettings | null>(null);
  const deviceZone = browserTimeZone();

  useEffect(() => {
    let live = true;
    fetchSettings()
      .then(async (value) => {
        // First visit: adopt this device's time zone instead of UTC.
        const adopted =
          value.time_zone === "UTC" && deviceZone !== "UTC"
            ? await saveSettings({ time_zone: deviceZone }).catch(() => value)
            : value;
        if (live) setSettings(adopted);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [deviceZone]);

  if (settings === null) return null;

  const change = (changes: Partial<UserSettings>): void => {
    void saveSettings(changes)
      .then(setSettings)
      .catch(() => undefined);
  };

  return (
    <section className="panel">
      <div className="panel-title">{t("sh.settings.stitchingDay")}</div>
      <div className="text-muted" style={{ fontSize: 13 }}>
        {t("sh.settings.dayEndsHint")}
      </div>
      <label
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 12,
          minHeight: 48,
          fontSize: 14,
        }}
      >
        {t("sh.settings.dayEndsAt")}
        <select
          value={settings.day_ends_at}
          onChange={(event) => change({ day_ends_at: event.target.value })}
        >
          {TIMES.map((time) => (
            <option key={time} value={time}>
              {time}
            </option>
          ))}
        </select>
      </label>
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
        <span>{t("sh.settings.timeZone", { zone: settings.time_zone })}</span>
        {settings.time_zone !== deviceZone && (
          <button
            type="button"
            className="btn btn-secondary"
            style={{ minHeight: 40 }}
            onClick={() => change({ time_zone: deviceZone })}
          >
            {t("sh.settings.useDeviceZone", { zone: deviceZone })}
          </button>
        )}
      </div>
      <label
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 12,
          minHeight: 48,
          fontSize: 14,
        }}
      >
        {t("sh.settings.showStreak")}
        <input
          type="checkbox"
          role="switch"
          checked={settings.show_streak}
          onChange={(event) => change({ show_streak: event.target.checked })}
        />
      </label>
      {/* StitchHaven (phase 0.5): waste allowance used by Threads → Shopping. */}
      <div className="text-muted" style={{ fontSize: 13 }}>{t("sh.settings.waste")}</div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        {[10, 15, 20, 30].map((percent) => (
          <button
            key={percent}
            type="button"
            className={settings.waste_percent === percent ? "btn btn-primary" : "btn btn-secondary"}
            style={{ minHeight: 44, minWidth: 56, padding: "0 12px", fontSize: 14 }}
            aria-pressed={settings.waste_percent === percent}
            onClick={() => change({ waste_percent: percent })}
          >
            {percent} %
          </button>
        ))}
      </div>
    </section>
  );
}
