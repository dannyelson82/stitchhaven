// StitchHaven (phase 0.5): the Threads section — shopping list for every chart,
// the stash, the colour card with "match to my card" calibration, and the brand
// converter. Server routes: backend/app/api/threads.py.
import { useCallback, useEffect, useMemo, useState } from "react";

import { useT } from "../i18n";
import { useNumberFormat } from "../lib/format";
import { cssColour, labToHex, labToP3, nudge, type Lab } from "../lib/shColour";
import {
  calibrationFileUrl,
  convertThread,
  fetchShopping,
  fetchStash,
  fetchThreads,
  resetCalibration,
  saveCalibration,
  saveStash,
  type Conversion,
  type Shopping,
  type StashThread,
  type Thread,
} from "../lib/shThreads";
import { HelpButton } from "./ShHelp";
import { SettingsIcon } from "./Icons";

type Tab = "shopping" | "stash" | "colours" | "convert";

function Swatch({
  hex,
  p3,
  size = 34,
}: {
  hex: string;
  p3?: string | null;
  size?: number;
}) {
  return (
    <span
      className="sh-swatch"
      aria-hidden="true"
      style={{ width: size, height: size, background: cssColour(hex, p3) }}
    />
  );
}

function skeins(fmt: (value: number) => string, value: number): string {
  return fmt(Math.round(value * 10) / 10);
}

function ShoppingTab({ onStashChanged }: { onStashChanged: number }) {
  const t = useT();
  const fmt = useNumberFormat();
  const [data, setData] = useState<Shopping | null>(null);
  const [failed, setFailed] = useState(false);
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    fetchShopping()
      .then(setData)
      .catch(() => setFailed(true));
  }, [onStashChanged]);
  if (failed) return <p className="text-muted">{t("sh.threads.offline")}</p>;
  if (data === null)
    return <p className="text-muted">{t("sh.threads.loading")}</p>;
  const toBuy = data.lines.filter((line) => line.to_buy > 0);
  const total = toBuy.reduce((sum, line) => sum + line.to_buy, 0);
  const projects = new Set(
    data.lines.flatMap((line) => line.projects.map((p) => p.pattern_id)),
  );
  const share = async (): Promise<void> => {
    const text = [
      t("sh.threads.shareTitle"),
      ...toBuy.map(
        (line) => `${line.brand} ${line.code} ${line.name}: ${line.to_buy}`,
      ),
    ].join("\n");
    if (typeof navigator.share === "function") {
      await navigator
        .share({ title: t("sh.threads.shareTitle"), text })
        .catch(() => undefined);
    } else {
      await navigator.clipboard?.writeText(text);
      setCopied(true);
    }
  };
  return (
    <>
      <div className="sh-summary">
        <div style={{ display: "grid", gap: 3 }}>
          <div className="sh-summary-title">
            {t("sh.threads.buyTotal", { count: total })}
          </div>
          <div className="sh-summary-sub">
            {t("sh.threads.buySub", {
              colours: toBuy.length,
              projects: projects.size,
            })}
          </div>
        </div>
        {toBuy.length > 0 && (
          <button
            type="button"
            className="sh-summary-btn"
            onClick={() => void share()}
          >
            {copied ? t("sh.threads.copied") : t("sh.threads.share")}
          </button>
        )}
      </div>
      <ul className="sh-thread-list" aria-label={t("sh.threads.tab.shopping")}>
        {data.lines.map((line) => (
          <li key={`${line.brand}-${line.code}`} className="sh-thread-row">
            <Swatch hex={line.hex} />
            <div className="sh-thread-text">
              <div>
                <strong>
                  {line.brand} {line.code}
                </strong>{" "}
                <span className="text-muted">{line.name}</span>
              </div>
              <div className="text-muted sh-thread-why">
                {line.projects
                  .slice(0, 2)
                  .map((p) => `${p.pattern_name} ${skeins(fmt, p.skeins)}`)
                  .join(" · ")}
                {line.projects.length > 2 &&
                  ` ${t("sh.threads.moreCharts", { count: line.projects.length - 2 })}`}
                {" · "}
                {t("sh.threads.have", { count: fmt(line.owned) })}
              </div>
            </div>
            <div className="sh-thread-count">
              <strong className="num">{line.to_buy}</strong>
              <span className="text-muted">{t("sh.threads.toBuy")}</span>
            </div>
          </li>
        ))}
      </ul>
      {data.lines.length === 0 && (
        <p className="text-muted">{t("sh.threads.nothingNeeded")}</p>
      )}
      <p
        className="text-muted"
        style={{ fontSize: 12, lineHeight: 1.45, margin: 0 }}
      >
        {t("sh.threads.estimateNote", { percent: data.waste_percent })}
      </p>
    </>
  );
}

function StashTab({
  threads,
  onChanged,
}: {
  threads: Thread[];
  onChanged: () => void;
}) {
  const t = useT();
  const fmt = useNumberFormat();
  const [stash, setStash] = useState<StashThread[] | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    fetchStash()
      .then(setStash)
      .catch(() => setStash([]));
  }, []);
  useEffect(load, [load]);
  const set = async (
    brand: string,
    threadCode: string,
    value: number,
  ): Promise<void> => {
    try {
      await saveStash(brand, threadCode, Math.max(0, value));
      load();
      onChanged();
    } catch {
      setError(t("sh.threads.offline"));
    }
  };
  const add = (): void => {
    const wanted = code.trim().toLowerCase();
    const thread = threads.find((item) => item.code.toLowerCase() === wanted);
    if (thread === undefined) {
      setError(t("sh.threads.unknownCode", { code: code.trim() }));
      return;
    }
    setError(null);
    setCode("");
    const current =
      stash?.find((s) => s.code.toLowerCase() === wanted)?.skeins ?? 0;
    void set(thread.brand, thread.code, current + 1);
  };
  return (
    <>
      <form
        className="sh-stash-add"
        onSubmit={(event) => {
          event.preventDefault();
          add();
        }}
      >
        <input
          className="input"
          inputMode="text"
          autoCapitalize="none"
          value={code}
          onChange={(event) => setCode(event.target.value)}
          placeholder={t("sh.threads.addPlaceholder")}
          aria-label={t("sh.threads.addLabel")}
        />
        <button
          type="submit"
          className="btn btn-primary"
          style={{ minHeight: 44 }}
        >
          {t("sh.threads.add")}
        </button>
      </form>
      {error !== null && (
        <p
          role="alert"
          style={{ margin: 0, color: "var(--color-danger, #b42318)" }}
        >
          {error}
        </p>
      )}
      {stash !== null && stash.length === 0 && (
        <p className="text-muted">{t("sh.threads.stashEmpty")}</p>
      )}
      <ul className="sh-thread-list" aria-label={t("sh.threads.tab.stash")}>
        {(stash ?? []).map((item) => (
          <li key={`${item.brand}-${item.code}`} className="sh-thread-row">
            <Swatch hex={item.hex} />
            <div className="sh-thread-text">
              <div>
                <strong>
                  {item.brand} {item.code}
                </strong>{" "}
                <span className="text-muted">{item.name}</span>
              </div>
            </div>
            <div className="sh-stepper">
              <button
                type="button"
                className="sh-icon-btn"
                aria-label={t("sh.threads.less", { code: item.code })}
                onClick={() => void set(item.brand, item.code, item.skeins - 1)}
              >
                −
              </button>
              <span
                className="num"
                aria-label={t("sh.threads.skeinCount", { count: item.skeins })}
              >
                {fmt(item.skeins)}
              </span>
              <button
                type="button"
                className="sh-icon-btn"
                aria-label={t("sh.threads.more", { code: item.code })}
                onClick={() => void set(item.brand, item.code, item.skeins + 1)}
              >
                +
              </button>
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

const STEP = { lighter: 1.5, warmer: 1.5, vivid: 1 };

function Calibrate({
  thread,
  onClose,
  onSaved,
}: {
  thread: Thread;
  onClose: () => void;
  onSaved: (thread: Thread) => void;
}) {
  const t = useT();
  const [lab, setLab] = useState<Lab>(thread.lab);
  const [busy, setBusy] = useState(false);
  const hex = labToHex(lab);
  const move = (change: {
    lighter?: number;
    warmer?: number;
    vivid?: number;
  }): void => setLab((current) => nudge(current, change));
  const controls: [string, () => void][] = [
    [t("sh.calibrate.darker"), () => move({ lighter: -STEP.lighter })],
    [t("sh.calibrate.lighter"), () => move({ lighter: STEP.lighter })],
    [t("sh.calibrate.cooler"), () => move({ warmer: -STEP.warmer })],
    [t("sh.calibrate.warmer"), () => move({ warmer: STEP.warmer })],
    [t("sh.calibrate.lessVivid"), () => move({ vivid: -STEP.vivid })],
    [t("sh.calibrate.moreVivid"), () => move({ vivid: STEP.vivid })],
  ];
  const run = async (action: () => Promise<Thread>): Promise<void> => {
    setBusy(true);
    try {
      onSaved(await action());
    } finally {
      setBusy(false);
    }
  };
  return (
    <div
      className="sh-calibrate"
      role="dialog"
      aria-modal="true"
      aria-label={t("sh.calibrate.title")}
    >
      <div
        className="sh-calibrate-swatch"
        data-testid="calibrate-swatch"
        data-hex={hex}
        style={{ background: cssColour(hex, labToP3(lab)) }}
      />
      <div className="sh-calibrate-panel">
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            gap: 8,
            alignItems: "baseline",
          }}
        >
          <strong>
            {thread.brand} {thread.code} · {thread.name}
          </strong>
          <span className="text-muted" style={{ fontSize: 13 }}>
            {thread.checked_at
              ? t("sh.calibrate.checked")
              : t("sh.calibrate.notChecked")}
          </span>
        </div>
        <p
          className="text-muted"
          style={{ margin: 0, fontSize: 13, lineHeight: 1.45 }}
        >
          {t("sh.calibrate.tips")}
        </p>
        <div className="sh-calibrate-grid">
          {controls.map(([label, action]) => (
            <button
              key={label}
              type="button"
              className="btn btn-secondary"
              onClick={action}
            >
              {label}
            </button>
          ))}
        </div>
        <button
          type="button"
          className="btn btn-primary"
          style={{ minHeight: 48 }}
          disabled={busy}
          onClick={() =>
            void run(() => saveCalibration(thread.brand, thread.code, lab))
          }
        >
          {t("sh.calibrate.save")}
        </button>
        <div style={{ display: "flex", gap: 8 }}>
          {thread.checked_at !== null && (
            <button
              type="button"
              className="btn btn-secondary"
              style={{ flex: 1, minHeight: 44 }}
              disabled={busy}
              onClick={() =>
                void run(() => resetCalibration(thread.brand, thread.code))
              }
            >
              {t("sh.calibrate.reset")}
            </button>
          )}
          <button
            type="button"
            className="btn btn-secondary"
            style={{ flex: 1, minHeight: 44 }}
            onClick={onClose}
          >
            {t("sh.calibrate.cancel")}
          </button>
        </div>
      </div>
    </div>
  );
}

function ColoursTab({
  threads,
  onChanged,
}: {
  threads: Thread[];
  onChanged: (thread: Thread) => void;
}) {
  const t = useT();
  const [open, setOpen] = useState<Thread | null>(null);
  const [filter, setFilter] = useState<"all" | "unchecked">("all");
  const checked = threads.filter((thread) => thread.checked_at !== null).length;
  const shown =
    filter === "all"
      ? threads
      : threads.filter((thread) => thread.checked_at === null);
  return (
    <>
      <div className="card" style={{ padding: 12, display: "grid", gap: 8 }}>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            gap: 8,
          }}
        >
          <strong>
            {t("sh.calibrate.progress", { checked, total: threads.length })}
          </strong>
          <a href={calibrationFileUrl} download style={{ fontSize: 13 }}>
            {t("sh.calibrate.download")}
          </a>
        </div>
        <div className="sh-progress" aria-hidden="true">
          <span
            style={{
              width: `${threads.length ? (checked / threads.length) * 100 : 0}%`,
            }}
          />
        </div>
        <p
          className="text-muted"
          style={{ margin: 0, fontSize: 13, lineHeight: 1.45 }}
        >
          {t("sh.calibrate.intro")}
        </p>
        <div style={{ display: "flex", gap: 8 }}>
          {(["all", "unchecked"] as const).map((value) => (
            <button
              key={value}
              type="button"
              className={
                filter === value ? "btn btn-primary" : "btn btn-secondary"
              }
              style={{ minHeight: 40, padding: "0 12px", fontSize: 14 }}
              aria-pressed={filter === value}
              onClick={() => setFilter(value)}
            >
              {t(
                value === "all" ? "sh.calibrate.all" : "sh.calibrate.unchecked",
              )}
            </button>
          ))}
        </div>
      </div>
      <div
        className="sh-colour-grid"
        role="list"
        aria-label={t("sh.threads.tab.colours")}
      >
        {shown.map((thread) => (
          <button
            key={thread.code}
            type="button"
            role="listitem"
            className="sh-colour-cell"
            aria-label={`${thread.brand} ${thread.code} ${thread.name}${
              thread.checked_at ? ` (${t("sh.calibrate.checked")})` : ""
            }`}
            onClick={() => setOpen(thread)}
          >
            <span
              className="sh-colour-chip"
              style={{ background: cssColour(thread.hex, thread.p3) }}
            >
              {thread.checked_at !== null && (
                <span className="sh-colour-tick">✓</span>
              )}
            </span>
            <span className="num">{thread.code}</span>
          </button>
        ))}
      </div>
      {open !== null && (
        <Calibrate
          thread={open}
          onClose={() => setOpen(null)}
          onSaved={(thread) => {
            onChanged(thread);
            setOpen(null);
          }}
        />
      )}
    </>
  );
}

function closeness(
  deltaE: number,
): "sh.convert.veryClose" | "sh.convert.close" | "sh.convert.different" {
  return deltaE < 2
    ? "sh.convert.veryClose"
    : deltaE < 5
      ? "sh.convert.close"
      : "sh.convert.different";
}

function ConvertTab({ threads }: { threads: Thread[] }) {
  const t = useT();
  const fmt = useNumberFormat();
  const [from, setFrom] = useState<"DMC" | "Anchor">("DMC");
  const [code, setCode] = useState("");
  const [result, setResult] = useState<Conversion[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const to = from === "DMC" ? "Anchor" : "DMC";
  const source = useMemo(
    () =>
      from === "DMC"
        ? threads.find(
            (x) => x.code.toLowerCase() === code.trim().toLowerCase(),
          )
        : undefined,
    [threads, from, code],
  );
  const run = async (): Promise<void> => {
    setError(null);
    setResult(null);
    try {
      setResult(await convertThread(from, code.trim(), to));
    } catch {
      setError(t("sh.threads.unknownCode", { code: code.trim() }));
    }
  };
  return (
    <>
      <div style={{ display: "flex", gap: 8 }}>
        {(["DMC", "Anchor"] as const).map((brand) => (
          <button
            key={brand}
            type="button"
            className={from === brand ? "btn btn-primary" : "btn btn-secondary"}
            style={{ flex: 1, minHeight: 44 }}
            aria-pressed={from === brand}
            onClick={() => {
              setFrom(brand);
              setResult(null);
            }}
          >
            {t("sh.convert.from", {
              from: brand,
              to: brand === "DMC" ? "Anchor" : "DMC",
            })}
          </button>
        ))}
      </div>
      <form
        className="sh-stash-add"
        onSubmit={(event) => {
          event.preventDefault();
          void run();
        }}
      >
        <input
          className="input"
          value={code}
          autoCapitalize="none"
          onChange={(event) => setCode(event.target.value)}
          placeholder={t("sh.convert.placeholder", { brand: from })}
          aria-label={t("sh.convert.label", { brand: from })}
        />
        <button
          type="submit"
          className="btn btn-primary"
          style={{ minHeight: 44 }}
          disabled={!code.trim()}
        >
          {t("sh.convert.go")}
        </button>
      </form>
      {error !== null && (
        <p
          role="alert"
          style={{ margin: 0, color: "var(--color-danger, #b42318)" }}
        >
          {error}
        </p>
      )}
      {result !== null && (
        <ul className="sh-thread-list" aria-label={t("sh.convert.results")}>
          {result.map((item) => (
            <li key={item.thread.code} className="sh-thread-row">
              {source !== undefined && (
                <Swatch hex={source.hex} p3={source.p3} />
              )}
              <Swatch hex={item.thread.hex} p3={item.thread.p3} />
              <div className="sh-thread-text">
                <div>
                  <strong>
                    {item.thread.brand} {item.thread.code}
                  </strong>{" "}
                  <span className="text-muted">{item.thread.name}</span>
                </div>
                <div className="text-muted sh-thread-why">
                  {t(closeness(item.delta_e))} (ΔE {fmt(item.delta_e)}) ·{" "}
                  {t(
                    item.confidence === "nearest"
                      ? "sh.convert.nearest"
                      : "sh.convert.fromChart",
                  )}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
      <p
        className="text-muted"
        style={{ fontSize: 12, lineHeight: 1.45, margin: 0 }}
      >
        {t("sh.convert.note")}
      </p>
    </>
  );
}

export function ShThreadsScreen({
  wide,
  onSettings,
}: {
  wide: boolean;
  onSettings: () => void;
}) {
  const t = useT();
  const [tab, setTab] = useState<Tab>("shopping");
  const [threads, setThreads] = useState<Thread[]>([]);
  const [stashVersion, setStashVersion] = useState(0);
  useEffect(() => {
    fetchThreads()
      .then(setThreads)
      .catch(() => setThreads([]));
  }, []);
  const tabs: Tab[] = ["shopping", "stash", "colours", "convert"];
  return (
    <div className="screen sh-threads" style={{ maxWidth: 680 }}>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 8,
        }}
      >
        <h2 style={{ margin: 0 }}>{t("sh.threads.title")}</h2>
        <div style={{ display: "flex", gap: 8 }}>
          <HelpButton topic="threads" />
          {!wide && (
            <button
              type="button"
              className="sh-icon-btn"
              onClick={onSettings}
              aria-label={t("nav.settings")}
            >
              <SettingsIcon size={20} />
            </button>
          )}
        </div>
      </div>
      <div
        role="tablist"
        aria-label={t("sh.threads.views")}
        className="sh-tabs"
      >
        {tabs.map((value) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={tab === value}
            className="sh-tab"
            onClick={() => setTab(value)}
          >
            {t(`sh.threads.tab.${value}`)}
          </button>
        ))}
      </div>
      {tab === "shopping" && <ShoppingTab onStashChanged={stashVersion} />}
      {tab === "stash" && (
        <StashTab
          threads={threads}
          onChanged={() => setStashVersion((v) => v + 1)}
        />
      )}
      {tab === "colours" && (
        <ColoursTab
          threads={threads}
          onChanged={(changed) =>
            setThreads((list) =>
              list.map((item) => (item.code === changed.code ? changed : item)),
            )
          }
        />
      )}
      {tab === "convert" && <ConvertTab threads={threads} />}
    </div>
  );
}
