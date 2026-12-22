// StitchHaven (phase 0.6): Create mode wizard, steps 1–3 (addendum §4):
// Image → Size & fabric → Pick a version, then Start stitching.
// Phase 0.7: "Touch up first" opens the new chart in the editor.
import { useEffect, useRef, useState } from "react";

import { useI18n, useT } from "../i18n";
import { translateApiError } from "../lib/api";
import { type AiReview, fetchAiStatus, reviewVersion } from "../lib/shAi";
import { ShAiSuggestions } from "./ShAiSuggestions";
import type { TranslationKey } from "../i18n/fr";
import { useNumberFormat } from "../lib/format";
import {
  designImageUrl,
  fetchFabricKinds,
  fetchFabrics,
  findSubject,
  fixConfetti,
  makeVersions,
  startStitching,
  suggestFabrics,
  uploadDesign,
  type Crop,
  type Design,
  type Fabric,
  type FabricKind,
  type FabricSuggestion,
  type Version,
} from "../lib/shCreate";
import { HelpButton } from "./ShHelp";
import { drawVersion, ShVersionViewer } from "./ShVersionViewer";
import { SettingsIcon } from "./Icons";

type Step = 1 | 2 | 3;
const WHOLE: Crop = { x: 0, y: 0, w: 1, h: 1 };

function Steps({ step }: { step: Step }) {
  const t = useT();
  const names: TranslationKey[] = [
    "sh.create.step.image",
    "sh.create.step.size",
    "sh.create.step.pick",
    "sh.create.step.touch",
    "sh.create.step.stitch",
  ];
  return (
    <ol className="sh-steps" aria-label={t("sh.create.steps")}>
      {names.map((name, i) => (
        <li
          key={name}
          aria-current={i + 1 === step ? "step" : undefined}
          data-done={i + 1 < step}
        >
          <span className="sh-step-mark" aria-hidden="true">
            {i + 1 < step ? "✓" : i + 1}
          </span>
          {t(name)}
        </li>
      ))}
    </ol>
  );
}

/** StitchHaven: a whole-number box that only passes on values in range, so typing
 * "1" on the way to "120" doesn't resize the chart. */
function NumberBox({
  label,
  value,
  min,
  max,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  onChange: (value: number) => void;
}) {
  const [draft, setDraft] = useState(String(value));
  useEffect(() => setDraft(String(value)), [value]);
  return (
    <label className="sh-create-field">
      {label}
      <input
        className="input num"
        type="number"
        inputMode="numeric"
        min={min}
        max={max}
        value={draft}
        onChange={(event) => {
          setDraft(event.target.value);
          const next = Number(event.target.value);
          if (Number.isInteger(next) && next >= min && next <= max)
            onChange(next);
        }}
        onBlur={() => setDraft(String(value))}
      />
    </label>
  );
}

/** Step 1: drag on the picture to crop it. */
function CropBox({
  src,
  crop,
  onCrop,
}: {
  src: string;
  crop: Crop;
  onCrop: (crop: Crop) => void;
}) {
  const t = useT();
  const ref = useRef<HTMLDivElement>(null);
  const start = useRef<{ x: number; y: number } | null>(null);
  const at = (event: React.PointerEvent): { x: number; y: number } => {
    const box = ref.current!.getBoundingClientRect();
    return {
      x: Math.min(1, Math.max(0, (event.clientX - box.left) / box.width)),
      y: Math.min(1, Math.max(0, (event.clientY - box.top) / box.height)),
    };
  };
  return (
    <div
      ref={ref}
      className="sh-crop"
      aria-label={t("sh.create.cropHelp")}
      onPointerDown={(event) => {
        event.currentTarget.setPointerCapture(event.pointerId);
        start.current = at(event);
      }}
      onPointerMove={(event) => {
        if (start.current === null) return;
        const p = at(event);
        const s = start.current;
        const w = Math.abs(p.x - s.x);
        const h = Math.abs(p.y - s.y);
        if (w > 0.03 && h > 0.03)
          onCrop({ x: Math.min(p.x, s.x), y: Math.min(p.y, s.y), w, h });
      }}
      onPointerUp={() => {
        start.current = null;
      }}
    >
      <img src={src} alt="" draggable={false} />
      <div
        className="sh-crop-box"
        style={{
          left: `${crop.x * 100}%`,
          top: `${crop.y * 100}%`,
          width: `${crop.w * 100}%`,
          height: `${crop.h * 100}%`,
        }}
      />
    </div>
  );
}

function Preview({
  version,
  fabricHex,
}: {
  version: Version;
  fabricHex: string;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    if (ref.current !== null) drawVersion(ref.current, version, fabricHex);
  }, [version, fabricHex]);
  return <canvas ref={ref} className="sh-version-preview" aria-hidden="true" />;
}

// The server's limits (MIN_SIDE, MAX_SIDE in backend/app/api/create.py).
const MIN_SIDE = 20;
const MAX_SIDE = 1000;

const PRESET_NAME: Record<string, TranslationKey> = {
  beginner: "sh.create.preset.beginner",
  classic: "sh.create.preset.classic",
  detailed: "sh.create.preset.detailed",
  pixel: "sh.create.preset.pixel",
};
const PRESET_BLURB: Record<string, TranslationKey> = {
  beginner: "sh.create.blurb.beginner",
  classic: "sh.create.blurb.classic",
  detailed: "sh.create.blurb.detailed",
  pixel: "sh.create.blurb.pixel",
};
const GRADE: Record<string, TranslationKey> = {
  very_easy: "sh.create.grade.very_easy",
  good: "sh.create.grade.good",
  fair: "sh.create.grade.fair",
  challenging: "sh.create.grade.challenging",
};
const REASON: Record<string, TranslationKey> = {
  matches_background: "sh.create.reason.matches_background",
  light_classic: "sh.create.reason.light_classic",
  dark_glow: "sh.create.reason.dark_glow",
  soft_neutral: "sh.create.reason.soft_neutral",
};
const CHANGES: Record<string, TranslationKey> = {
  low: "sh.create.changes.low",
  medium: "sh.create.changes.medium",
  high: "sh.create.changes.high",
};

function useFabricName(): (fabric: Fabric | undefined) => string {
  const t = useT();
  return (fabric) => {
    if (fabric === undefined) return "";
    const key = `sh.fabric.${fabric.id}` as TranslationKey;
    const name = t(key);
    return name === key ? fabric.name : name;
  };
}

function useKindName(): (kind: FabricKind) => string {
  const t = useT();
  return (kind) => {
    const key = `sh.fabricKind.${kind.id}` as TranslationKey;
    const name = t(key);
    return name === key ? kind.name : name;
  };
}

export function ShCreateScreen({
  wide,
  onSettings,
  onOpenPattern,
  onEditPattern,
}: {
  wide: boolean;
  onSettings: () => void;
  onOpenPattern: (patternId: string) => void;
  /** Phase 0.7: open the new chart in the editor instead of the tracker. */
  onEditPattern?: (patternId: string) => void;
}) {
  const t = useT();
  const { language } = useI18n();
  const fmt = useNumberFormat();
  const fabricName = useFabricName();
  const [step, setStep] = useState<Step>(1);
  const [design, setDesign] = useState<Design | null>(null);
  const [name, setName] = useState("");
  const [crop, setCrop] = useState<Crop>(WHOLE);
  const [removeBackground, setRemoveBackground] = useState(false);
  const [outlines, setOutlines] = useState(false);
  const [subjectCrop, setSubjectCrop] = useState<Crop | null>(null);
  // StitchHaven (ADR 0026): "Review my preview" with local AI, when it is on.
  const [aiOn, setAiOn] = useState(false);
  const [reviews, setReviews] = useState<Record<string, AiReview>>({});
  const [width, setWidth] = useState(120);
  // StitchHaven: the width asked for when the 1000-stitch height limit made it smaller.
  const [limitedFrom, setLimitedFrom] = useState<number | null>(null);
  const [height, setHeight] = useState<number | null>(null);
  // StitchHaven: a chosen size and number of colours.
  const [keepShape, setKeepShape] = useState(true);
  const [chosenHeight, setChosenHeight] = useState(100);
  const [chooseColours, setChooseColours] = useState(false);
  const [colours, setColours] = useState(25);
  // StitchHaven: every kind of fabric with its counts (Aida, evenweave, linen, ...).
  const [kinds, setKinds] = useState<FabricKind[]>([]);
  const kindName = useKindName();
  const [kindId, setKindId] = useState("aida");
  const [count, setCount] = useState(14);
  const [overTwo, setOverTwo] = useState(false);
  const [fabricId, setFabricId] = useState("antique-white-aida");
  const [suggestions, setSuggestions] = useState<FabricSuggestion[]>([]);
  const [allFabrics, setAllFabrics] = useState<Fabric[]>([]);
  const [versions, setVersions] = useState<Version[]>([]);
  const [selected, setSelected] = useState<string>("classic");
  // StitchHaven: the version shown in "View full screen" (null: closed).
  const [viewing, setViewing] = useState<string | null>(null);
  const [busy, setBusy] = useState<TranslationKey | null>(null);
  const [error, setError] = useState<string | null>(null);
  const fabricKind = kinds.find((k) => k.id === kindId);

  useEffect(() => {
    fetchFabrics()
      .then(setAllFabrics)
      .catch(() => undefined);
    fetchFabricKinds()
      .then(setKinds)
      .catch(() => undefined);
  }, []);

  const chooseKind = (next: FabricKind): void => {
    setKindId(next.id);
    setCount(next.default_count);
    setOverTwo(next.over_two === "usual");
  };

  useEffect(() => {
    fetchAiStatus()
      .then((status) => setAiOn(status.enabled))
      .catch(() => setAiOn(false));
  }, []);

  // Step 2: suggestions follow the crop and the width (a little after the last change).
  useEffect(() => {
    if (step !== 2 || design === null) return;
    const id = window.setTimeout(() => {
      suggestFabrics(design.id, crop, width, keepShape ? null : chosenHeight)
        .then((out) => {
          setHeight(out.height);
          // StitchHaven: never squashed; too tall at this width → a narrower chart.
          if (out.width !== width) {
            setLimitedFrom(width);
            setWidth(out.width);
          }
          setSuggestions(out.suggestions);
          if (
            out.suggestions[0] &&
            !out.suggestions.some((s) => s.fabric.id === fabricId)
          ) {
            setFabricId(out.suggestions[0].fabric.id);
          }
        })
        .catch(() => setError(t("sh.threads.offline")));
    }, 300);
    return () => window.clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step, design, crop, width, keepShape, chosenHeight]);

  const fabric = allFabrics.find((f) => f.id === fabricId);
  const version = versions.find((v) => v.preset === selected) ?? versions[0];
  const perInch = overTwo ? count / 2 : count;
  // StitchHaven: colours made for the chosen kind of fabric come first.
  const fabricChoices = [
    ...allFabrics.filter((f) => f.type === kindId),
    ...allFabrics.filter((f) => f.type !== kindId),
  ];
  const finished = height === null ? null : [width / perInch, height / perInch];

  const run = async (
    label: TranslationKey,
    action: () => Promise<void>,
  ): Promise<void> => {
    setBusy(label);
    setError(null);
    try {
      await action();
    } catch (failure) {
      setError(
        failure instanceof Error && !failure.message.startsWith("HTTP")
          ? failure.message
          : t("sh.create.failed"),
      );
    } finally {
      setBusy(null);
    }
  };

  const header = (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        gap: 8,
      }}
    >
      <h2 style={{ margin: 0 }}>{t("sh.create.title")}</h2>
      <div style={{ display: "flex", gap: 8 }}>
        <HelpButton topic="create" />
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
  );

  return (
    <div className="screen sh-create" style={{ maxWidth: wide ? 1040 : 680 }}>
      {header}
      <Steps step={step} />
      {error !== null && (
        <p role="alert" className="sh-create-error">
          {error}
        </p>
      )}
      {busy !== null && (
        <p role="status" className="text-muted">
          {t(busy)}
        </p>
      )}

      {step === 1 && (
        <section className="card sh-create-card">
          <h3 style={{ margin: 0 }}>{t("sh.create.imageTitle")}</h3>
          <label
            className="btn btn-primary"
            style={{ minHeight: 48, justifySelf: "start" }}
          >
            {t(design === null ? "sh.create.choose" : "sh.create.chooseOther")}
            <input
              type="file"
              accept="image/*"
              hidden
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (file === undefined) return;
                void run("sh.create.uploading", async () => {
                  const made = await uploadDesign(file);
                  setDesign(made);
                  setName(made.name);
                  setCrop(WHOLE);
                  setVersions([]);
                  setSubjectCrop(null);
                  // StitchHaven (ADR 0027): offer "Crop to the subject" when one is found.
                  findSubject(made.id)
                    .then((found) => setSubjectCrop(found.crop))
                    .catch(() => setSubjectCrop(null));
                });
              }}
            />
          </label>
          {design !== null && (
            <>
              <CropBox
                src={designImageUrl(design.id)}
                crop={crop}
                onCrop={setCrop}
              />
              <p className="text-muted" style={{ margin: 0, fontSize: 13 }}>
                {t("sh.create.cropHelp")}
              </p>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => setCrop(WHOLE)}
                >
                  {t("sh.create.cropWhole")}
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => {
                    const aspect = design.image_width / design.image_height;
                    setCrop(
                      aspect >= 1
                        ? { x: (1 - 1 / aspect) / 2, y: 0, w: 1 / aspect, h: 1 }
                        : { x: 0, y: (1 - aspect) / 2, w: 1, h: aspect },
                    );
                  }}
                >
                  {t("sh.create.cropSquare")}
                </button>
                {subjectCrop !== null && (
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => setCrop(subjectCrop)}
                  >
                    {t("sh.create.cropSubject")}
                  </button>
                )}
              </div>
              <label className="sh-create-field">
                {t("sh.create.name")}
                <input
                  className="input"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                />
              </label>
              <label className="sh-create-switch">
                {t("sh.create.removeBackground")}
                <input
                  type="checkbox"
                  role="switch"
                  checked={removeBackground}
                  onChange={(event) =>
                    setRemoveBackground(event.target.checked)
                  }
                />
              </label>
              <label className="sh-create-switch">
                <span>
                  {t("sh.create.outlines")}
                  <br />
                  <span className="text-muted" style={{ fontSize: 13 }}>
                    {t("sh.create.outlinesHint")}
                  </span>
                </span>
                <input
                  type="checkbox"
                  role="switch"
                  checked={outlines}
                  onChange={(event) => setOutlines(event.target.checked)}
                />
              </label>
              <button
                type="button"
                className="btn btn-primary sh-create-next"
                onClick={() => setStep(2)}
              >
                {t("sh.create.next")}
              </button>
            </>
          )}
        </section>
      )}

      {step === 2 && design !== null && (
        <section className="card sh-create-card">
          <h3 style={{ margin: 0 }}>{t("sh.create.sizeTitle")}</h3>
          <label className="sh-create-field">
            <span>
              {t("sh.create.width")}{" "}
              <strong className="num">
                {height === null
                  ? t("sh.create.stitchesWide", { width })
                  : t("sh.create.stitchSize", { width, height })}
              </strong>
            </span>
            <input
              type="range"
              min={40}
              max={MAX_SIDE}
              step={2}
              value={Math.min(MAX_SIDE, Math.max(40, width))}
              aria-label={t("sh.create.width")}
              onChange={(event) => {
                setLimitedFrom(null);
                setWidth(Number(event.target.value));
              }}
            />
          </label>
          <div className="sh-create-size">
            <NumberBox
              label={t("sh.create.across")}
              value={width}
              min={MIN_SIDE}
              max={MAX_SIDE}
              onChange={(value) => {
                setLimitedFrom(null);
                setWidth(value);
              }}
            />
            <span aria-hidden="true">×</span>
            <NumberBox
              label={t("sh.create.down")}
              value={keepShape ? (height ?? 0) : chosenHeight}
              min={MIN_SIDE}
              max={MAX_SIDE}
              onChange={(value) => {
                if (keepShape) {
                  const shape =
                    (crop.w * design.image_width) /
                    (crop.h * design.image_height);
                  setWidth(
                    Math.min(
                      MAX_SIDE,
                      Math.max(MIN_SIDE, Math.round(value * shape)),
                    ),
                  );
                } else {
                  setChosenHeight(value);
                }
              }}
            />
          </div>
          {limitedFrom !== null && (
            <p className="text-muted" style={{ margin: 0, fontSize: 13 }}>
              {t("sh.create.heightLimit", {
                asked: limitedFrom,
                width,
                max: MAX_SIDE,
              })}
            </p>
          )}
          <label className="sh-create-switch">
            {t("sh.create.keepShape")}
            <input
              type="checkbox"
              role="switch"
              checked={keepShape}
              onChange={(event) => {
                setKeepShape(event.target.checked);
                if (!event.target.checked && height !== null)
                  setChosenHeight(height);
              }}
            />
          </label>
          {!keepShape && (
            <p className="text-muted" style={{ margin: 0, fontSize: 13 }}>
              {t("sh.create.trimmed")}
            </p>
          )}
          <label className="sh-create-switch">
            {t("sh.create.chooseColours")}
            <input
              type="checkbox"
              role="switch"
              checked={chooseColours}
              onChange={(event) => setChooseColours(event.target.checked)}
            />
          </label>
          {chooseColours && (
            <>
              <NumberBox
                label={t("sh.create.colours")}
                value={colours}
                min={2}
                max={100}
                onChange={setColours}
              />
              <p className="text-muted" style={{ margin: 0, fontSize: 13 }}>
                {t("sh.create.coloursHint")}
              </p>
            </>
          )}
          <div className="text-muted" style={{ fontSize: 13 }}>
            {t("sh.create.fabricKind")}
          </div>
          <div
            role="radiogroup"
            aria-label={t("sh.create.fabricKind")}
            style={{ display: "flex", gap: 8, flexWrap: "wrap" }}
          >
            {kinds.map((k) => (
              <button
                key={k.id}
                type="button"
                role="radio"
                aria-checked={k.id === kindId}
                className={
                  k.id === kindId ? "btn btn-primary" : "btn btn-secondary"
                }
                style={{ minHeight: 44, padding: "0 12px", fontSize: 14 }}
                onClick={() => chooseKind(k)}
              >
                {kindName(k)}
              </button>
            ))}
          </div>
          <div className="text-muted" style={{ fontSize: 13 }}>
            {t("sh.create.fabricCount")}
          </div>
          <div
            role="radiogroup"
            aria-label={t("sh.create.fabricCount")}
            style={{ display: "flex", gap: 8, flexWrap: "wrap" }}
          >
            {(fabricKind?.counts ?? [14]).map((c) => (
              <button
                key={c}
                type="button"
                role="radio"
                aria-checked={c === count}
                className={
                  c === count ? "btn btn-primary" : "btn btn-secondary"
                }
                style={{ minHeight: 44, padding: "0 12px", fontSize: 14 }}
                onClick={() => setCount(c)}
              >
                {t("sh.create.countValue", { count: c })}
              </button>
            ))}
          </div>
          {fabricKind !== undefined && fabricKind.over_two !== "never" && (
            <div
              role="radiogroup"
              aria-label={t("sh.create.overThreads")}
              style={{ display: "flex", gap: 8, flexWrap: "wrap" }}
            >
              {[false, true].map((two) => (
                <button
                  key={String(two)}
                  type="button"
                  role="radio"
                  aria-checked={overTwo === two}
                  className={
                    overTwo === two ? "btn btn-primary" : "btn btn-secondary"
                  }
                  style={{ minHeight: 44, padding: "0 12px", fontSize: 14 }}
                  onClick={() => setOverTwo(two)}
                >
                  {t(two ? "sh.create.overTwo" : "sh.create.overOne")}
                </button>
              ))}
            </div>
          )}
          {finished !== null && (
            <p style={{ margin: 0 }}>
              {t("sh.create.finished", {
                inches: `${fmt(Math.round(finished[0]! * 10) / 10)} × ${fmt(Math.round(finished[1]! * 10) / 10)}`,
                cm: `${fmt(Math.round(finished[0]! * 25.4) / 10)} × ${fmt(Math.round(finished[1]! * 25.4) / 10)}`,
              })}
            </p>
          )}
          <div className="text-muted" style={{ fontSize: 13 }}>
            {t("sh.create.fabricTitle")}
          </div>
          <div
            className="sh-fabric-list"
            role="radiogroup"
            aria-label={t("sh.create.fabricTitle")}
          >
            {suggestions.map((s) => (
              <button
                key={s.fabric.id}
                type="button"
                role="radio"
                aria-checked={fabricId === s.fabric.id}
                className="sh-fabric"
                onClick={() => setFabricId(s.fabric.id)}
              >
                <span
                  className="sh-swatch"
                  style={{ width: 40, height: 40, background: s.fabric.hex }}
                />
                <span style={{ display: "grid", gap: 2, textAlign: "left" }}>
                  <strong>{fabricName(s.fabric)}</strong>
                  <span className="text-muted" style={{ fontSize: 13 }}>
                    {t(REASON[s.reason] ?? "sh.create.reason.soft_neutral")}
                    {s.unstitched_percent >= 5 &&
                      ` ${t("sh.create.unstitched", { percent: fmt(Math.round(s.unstitched_percent)) })}`}
                  </span>
                  {s.low_contrast_percent >= 10 && (
                    <span
                      style={{
                        fontSize: 13,
                        color: "var(--color-warning, #7a3e0e)",
                      }}
                    >
                      {t("sh.create.lowContrast", {
                        percent: fmt(Math.round(s.low_contrast_percent)),
                      })}
                    </span>
                  )}
                </span>
              </button>
            ))}
          </div>
          <label className="sh-create-field">
            {t("sh.create.otherFabric")}
            <select
              className="input"
              value={fabricId}
              onChange={(event) => setFabricId(event.target.value)}
            >
              {fabricChoices.map((f) => (
                <option key={f.id} value={f.id}>
                  {fabricName(f)}
                </option>
              ))}
            </select>
          </label>
          <div style={{ display: "flex", gap: 8 }}>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => setStep(1)}
            >
              {t("sh.create.back")}
            </button>
            <button
              type="button"
              className="btn btn-primary sh-create-next"
              disabled={busy !== null}
              onClick={() =>
                void run("sh.create.making", async () => {
                  setVersions(
                    await makeVersions(design.id, {
                      crop,
                      width,
                      fabric_id: fabricId,
                      count,
                      over_two: overTwo,
                      fabric_kind: kindId,
                      remove_background: removeBackground,
                      outlines,
                      height: keepShape ? null : chosenHeight,
                      max_colours: chooseColours ? colours : null,
                    }),
                  );
                  setSelected("classic");
                  setStep(3);
                })
              }
            >
              {t("sh.create.makeVersions")}
            </button>
          </div>
        </section>
      )}

      {step === 3 && design !== null && version !== undefined && (
        <section className="sh-create-pick">
          <div>
            <h3 style={{ margin: 0 }}>{t("sh.create.pickTitle")}</h3>
            <p
              className="text-muted"
              style={{ margin: "4px 0 0", fontSize: 13 }}
            >
              {name} ·{" "}
              {t("sh.create.stitchSize", {
                width: version.width,
                height: version.height,
              })}{" "}
              · {fabricName(fabric)} ·{" "}
              {t("sh.create.inches", {
                size: `${fmt(version.finished_inches[0])} × ${fmt(version.finished_inches[1])}`,
              })}
            </p>
          </div>
          <div
            className="sh-versions"
            role="radiogroup"
            aria-label={t("sh.create.pickTitle")}
          >
            {versions.map((v) => (
              <button
                key={v.id}
                type="button"
                role="radio"
                aria-checked={v.preset === version.preset}
                className="sh-version"
                onClick={() => setSelected(v.preset)}
              >
                <Preview version={v} fabricHex={fabric?.hex ?? "#f4ecdc"} />
                <strong>
                  {t(PRESET_NAME[v.preset] ?? "sh.create.preset.classic")}
                </strong>
                <span className="num">
                  {t("sh.create.colourCount", { count: v.report.colours })}
                </span>
                <span className="text-muted" style={{ fontSize: 13 }}>
                  {t(PRESET_BLURB[v.preset] ?? "sh.create.blurb.classic")}
                </span>
              </button>
            ))}
          </div>
          <div>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => setViewing(version.preset)}
            >
              {t("sh.create.viewFullScreen")}
            </button>
          </div>
          {viewing !== null && (
            <ShVersionViewer
              versions={versions}
              current={viewing}
              fabricHex={fabric?.hex ?? "#f4ecdc"}
              names={(preset) =>
                PRESET_NAME[preset] ?? "sh.create.preset.classic"
              }
              onShow={setViewing}
              onPick={setSelected}
              onClose={() => setViewing(null)}
            />
          )}
          <div
            className="card sh-report"
            aria-label={t("sh.create.reportTitle", {
              name: t(
                PRESET_NAME[version.preset] ?? "sh.create.preset.classic",
              ),
            })}
          >
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                gap: 8,
                alignItems: "center",
              }}
            >
              <strong>
                {t("sh.create.reportTitle", {
                  name: t(
                    PRESET_NAME[version.preset] ?? "sh.create.preset.classic",
                  ),
                })}
              </strong>
              <span className="sh-grade" data-grade={version.report.grade}>
                {t(GRADE[version.report.grade] ?? "sh.create.grade.fair")}
              </span>
            </div>
            <dl className="sh-report-grid">
              <div>
                <dt>{t("sh.create.m.colours")}</dt>
                <dd className="num">{version.report.colours}</dd>
              </div>
              <div data-warn={version.report.lone_percent >= 1}>
                <dt>{t("sh.create.m.lone")}</dt>
                <dd className="num">{fmt(version.report.lone_percent)} %</dd>
                <span>
                  {t(
                    version.report.lone_percent >= 1
                      ? "sh.create.m.loneOver"
                      : "sh.create.m.loneTarget",
                  )}
                </span>
              </div>
              <div>
                <dt>{t("sh.create.m.patch")}</dt>
                <dd className="num">{fmt(version.report.average_patch)}</dd>
                <span>{t("sh.create.m.patchUnit")}</span>
              </div>
              <div data-warn={version.report.rare_colours > 5}>
                <dt>{t("sh.create.m.rare")}</dt>
                <dd className="num">{version.report.rare_colours}</dd>
                <span>{t("sh.create.m.rareUnit")}</span>
              </div>
              <div>
                <dt>{t("sh.create.m.changes")}</dt>
                <dd>
                  {t(
                    CHANGES[version.report.thread_changes] ??
                      "sh.create.changes.medium",
                  )}
                </dd>
                <span>{t("sh.create.m.changesUnit")}</span>
              </div>
              <div>
                <dt>{t("sh.create.m.skeins")}</dt>
                <dd className="num">{version.report.skeins}</dd>
                <span>
                  {t("sh.create.m.skeinsUnit", {
                    percent: version.report.waste_percent,
                  })}
                </span>
              </div>
            </dl>
            {(version.report.busy_rows > 0 ||
              version.report.scattered_colours > 0) && (
              <p className="text-muted" style={{ margin: 0, fontSize: 13 }}>
                {t("sh.create.stitchability", {
                  rows: version.report.busy_rows,
                  colours: version.report.scattered_colours,
                })}
              </p>
            )}
            {version.report.kept_spots > 0 && (
              <p className="text-muted" style={{ margin: 0, fontSize: 13 }}>
                {t("sh.create.keptSpots", { count: version.report.kept_spots })}
              </p>
            )}
            {version.faces > 0 && (
              <p className="text-muted" style={{ margin: 0, fontSize: 13 }}>
                {t("sh.create.faces", { count: version.faces })}
              </p>
            )}
            {version.small_faces > 0 && (
              <p
                style={{
                  margin: 0,
                  fontSize: 13,
                  color: "var(--color-warning, #7a3e0e)",
                }}
              >
                {t("sh.create.smallFaces", { count: version.small_faces })}
              </p>
            )}
            {version.text_lines > 0 && (
              <p className="text-muted" style={{ margin: 0, fontSize: 13 }}>
                {t("sh.create.textLines", { count: version.text_lines })}
              </p>
            )}
            {version.text_readable_width !== null && (
              <p
                style={{
                  margin: 0,
                  fontSize: 13,
                  color: "var(--color-warning, #7a3e0e)",
                }}
              >
                {version.text_readable_width <= MAX_SIDE
                  ? t("sh.create.textSmall", {
                      width: version.text_readable_width,
                    })
                  : t("sh.create.textTooSmall", { max: MAX_SIDE })}
              </p>
            )}
            {version.backstitch.length > 0 && (
              <p className="text-muted" style={{ margin: 0, fontSize: 13 }}>
                {t("sh.create.outlineCount", {
                  count: version.backstitch.length,
                  code:
                    version.palette[version.backstitch_colour - 1]?.code ?? "",
                })}
              </p>
            )}
            {version.palette.some((p) => p.low_contrast) && (
              <p
                style={{
                  margin: 0,
                  fontSize: 13,
                  color: "var(--color-warning, #7a3e0e)",
                }}
              >
                {t("sh.create.paletteLowContrast", {
                  codes: version.palette
                    .filter((p) => p.low_contrast)
                    .map((p) => p.code)
                    .join(", "),
                })}
              </p>
            )}
            <button
              type="button"
              className="btn btn-secondary"
              style={{ minHeight: 44 }}
              disabled={version.report.lone_stitches === 0 || busy !== null}
              onClick={() =>
                void run("sh.create.fixing", async () => {
                  const fixed = await fixConfetti(design.id, version.id);
                  setVersions((list) =>
                    list.map((v) => (v.preset === fixed.preset ? fixed : v)),
                  );
                })
              }
            >
              {version.report.lone_stitches === 0
                ? t("sh.create.nothingToFix")
                : t("sh.create.fix", { count: version.report.lone_stitches })}
            </button>
            <p className="text-muted" style={{ margin: 0, fontSize: 12 }}>
              {t("sh.create.fixNote")}
            </p>
            {aiOn && reviews[version.id] === undefined && (
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy !== null}
                onClick={() => {
                  setBusy("sh.ai.reviewing");
                  setError(null);
                  reviewVersion(design.id, version.id, language)
                    .then((review) =>
                      setReviews((all) => ({ ...all, [version.id]: review })),
                    )
                    .catch((failure: unknown) =>
                      setError(translateApiError(t, failure)),
                    )
                    .finally(() => setBusy(null));
                }}
              >
                {t("sh.ai.review")}
              </button>
            )}
            {reviews[version.id] !== undefined && (
              <ShAiSuggestions review={reviews[version.id]!} />
            )}
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => setStep(2)}
            >
              {t("sh.create.back")}
            </button>
            <button
              type="button"
              className="btn btn-primary sh-create-next"
              disabled={busy !== null}
              onClick={() =>
                void run("sh.create.starting", async () => {
                  const started = await startStitching(
                    design.id,
                    version.id,
                    name.trim() || design.name,
                  );
                  onOpenPattern(started.pattern_id);
                })
              }
            >
              {t("sh.create.start")}
            </button>
            {onEditPattern !== undefined && (
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy !== null}
                onClick={() =>
                  void run("sh.create.starting", async () => {
                    const started = await startStitching(
                      design.id,
                      version.id,
                      name.trim() || design.name,
                    );
                    onEditPattern(started.pattern_id);
                  })
                }
              >
                {t("sh.create.touchUp")}
              </button>
            )}
          </div>
          <p className="text-muted" style={{ margin: 0, fontSize: 12 }}>
            {t("sh.create.touchLater")}
          </p>
        </section>
      )}
    </div>
  );
}
