// StitchHaven (phase 0.4): stats by stitching day (backend/app/stats.py):
// today, streak, finish estimate, a daily target for a chosen date, and a
// month view that goes back to the first stitch (kept forever).
import { useEffect, useMemo, useState } from "react";

import { useI18n } from "../i18n";
import { localeTag, useNumberFormat } from "../lib/format";
import { fetchPatternStats, type PatternStats } from "../lib/shComfort";

interface Props {
  patternId: string;
  /** Changes whenever progress changes, to refresh the numbers. */
  progressVersion: number;
}

function monthKey(isoDate: string): string {
  return isoDate.slice(0, 7);
}

function addMonths(key: string, delta: number): string {
  const [year, month] = key.split("-").map(Number) as [number, number];
  const date = new Date(Date.UTC(year, month - 1 + delta, 1));
  return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, "0")}`;
}

export function ShDayStats({ patternId, progressVersion }: Props) {
  const { t, language } = useI18n();
  const formatNumber = useNumberFormat();
  const [stats, setStats] = useState<PatternStats | null>(null);
  const [target, setTarget] = useState("");
  const [month, setMonth] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    fetchPatternStats(patternId, target || undefined)
      .then((value) => {
        if (!live) return;
        setStats(value);
        setMonth((current) => current ?? monthKey(value.today));
      })
      .catch(() => live && setStats(null));
    return () => {
      live = false;
    };
  }, [patternId, progressVersion, target]);

  const byDay = useMemo(
    () => new Map((stats?.days ?? []).map((day) => [day.date, day.stitches])),
    [stats],
  );
  const firstMonth =
    stats?.days[0] !== undefined ? monthKey(stats.days[0].date) : null;

  if (stats === null || month === null) return null;

  const dateLabel = (iso: string): string =>
    new Intl.DateTimeFormat(localeTag(language), {
      dateStyle: "medium",
      timeZone: "UTC",
    }).format(new Date(`${iso}T00:00:00Z`));
  const [year, monthNumber] = month.split("-").map(Number) as [number, number];
  const daysInMonth = new Date(Date.UTC(year, monthNumber, 0)).getUTCDate();
  const firstWeekday =
    (new Date(Date.UTC(year, monthNumber - 1, 1)).getUTCDay() + 6) % 7;
  const monthTotal = Array.from(
    { length: daysInMonth },
    (_, i) => byDay.get(`${month}-${String(i + 1).padStart(2, "0")}`) ?? 0,
  ).reduce((a, b) => a + b, 0);
  const peak = Math.max(1, ...Array.from(byDay.values()));
  const monthTitle = new Intl.DateTimeFormat(localeTag(language), {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(Date.UTC(year, monthNumber - 1, 1)));

  const tile = {
    padding: 16,
    borderRadius: 20,
    background: "var(--color-surface)",
  } as const;
  const big = { fontFamily: "var(--font-heading)", fontSize: 26 } as const;
  const small = { fontSize: 12 } as const;

  return (
    <section aria-label={t("sh.stats.byDay")} style={{ marginBottom: 16 }}>
      <h3 style={{ margin: "0 0 10px" }}>{t("sh.stats.byDay")}</h3>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))",
          gap: 12,
          marginBottom: 12,
        }}
      >
        <div style={tile}>
          <div className="text-muted" style={small}>
            {t("sh.stats.today")}
          </div>
          <div style={big}>{formatNumber(stats.today_stitches)}</div>
        </div>
        {stats.show_streak && (
          <div style={tile}>
            <div className="text-muted" style={small}>
              {t("sh.stats.streak")}
            </div>
            <div style={big}>
              {t("sh.stats.streakDays", { count: stats.streak })}
            </div>
          </div>
        )}
        <div style={tile}>
          <div className="text-muted" style={small}>
            {t("sh.stats.average")}
          </div>
          <div style={big}>
            {formatNumber(Math.round(stats.average_per_day))}
          </div>
        </div>
        <div style={tile}>
          <div className="text-muted" style={small}>
            {t("sh.stats.finish")}
          </div>
          <div style={{ ...big, fontSize: 20 }}>
            {stats.finish_estimate !== null
              ? dateLabel(stats.finish_estimate)
              : t("sh.stats.finishUnknown")}
          </div>
        </div>
      </div>

      <div style={{ ...tile, marginBottom: 12 }}>
        <label
          style={{
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            gap: 10,
            fontSize: 14,
          }}
        >
          {t("sh.stats.targetLabel")}
          <input
            type="date"
            value={target}
            min={stats.today}
            onChange={(event) => setTarget(event.target.value)}
          />
        </label>
        {stats.per_day_for_target !== null && (
          <div style={{ marginTop: 8, fontSize: 14 }}>
            {t("sh.stats.targetResult", {
              count: formatNumber(stats.per_day_for_target),
            })}
          </div>
        )}
      </div>

      <div style={tile}>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            marginBottom: 8,
          }}
        >
          <button
            type="button"
            className="btn btn-secondary"
            style={{ minHeight: 36 }}
            disabled={firstMonth === null || month <= firstMonth}
            onClick={() => setMonth(addMonths(month, -1))}
            aria-label={t("sh.stats.prevMonth")}
          >
            ‹
          </button>
          <div style={{ textAlign: "center" }}>
            <div style={{ fontWeight: 600, textTransform: "capitalize" }}>
              {monthTitle}
            </div>
            <div className="text-muted" style={small}>
              {t("sh.stats.monthTotal", { count: formatNumber(monthTotal) })}
            </div>
          </div>
          <button
            type="button"
            className="btn btn-secondary"
            style={{ minHeight: 36 }}
            disabled={month >= monthKey(stats.today)}
            onClick={() => setMonth(addMonths(month, 1))}
            aria-label={t("sh.stats.nextMonth")}
          >
            ›
          </button>
        </div>
        <div
          role="grid"
          aria-label={monthTitle}
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(7, 1fr)",
            gap: 4,
          }}
        >
          {Array.from({ length: firstWeekday }, (_, i) => (
            <span key={`pad-${i}`} />
          ))}
          {Array.from({ length: daysInMonth }, (_, i) => {
            const iso = `${month}-${String(i + 1).padStart(2, "0")}`;
            const count = byDay.get(iso) ?? 0;
            const level = count > 0 ? 0.25 + 0.75 * (count / peak) : 0;
            return (
              <div
                key={iso}
                role="gridcell"
                title={`${dateLabel(iso)}: ${formatNumber(count)}`}
                aria-label={`${dateLabel(iso)}: ${formatNumber(count)}`}
                style={{
                  aspectRatio: "1",
                  borderRadius: 8,
                  display: "grid",
                  placeItems: "center",
                  fontSize: 11,
                  background:
                    level > 0
                      ? `color-mix(in srgb, var(--color-accent) ${Math.round(level * 100)}%, transparent)`
                      : "var(--color-bg)",
                  outline:
                    iso === stats.today
                      ? "2px solid var(--color-accent)"
                      : undefined,
                }}
              >
                {i + 1}
              </div>
            );
          })}
        </div>
        <div className="text-muted" style={{ ...small, marginTop: 8 }}>
          {t("sh.stats.dayEndsNote", {
            time: stats.day_ends_at,
            zone: stats.time_zone,
          })}
        </div>
      </div>
    </section>
  );
}
