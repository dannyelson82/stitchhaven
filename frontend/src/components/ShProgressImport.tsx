// StitchHaven (phase 0.8, ADR 0014): bring progress in from another app or a paper chart.
// Steps: choose where it comes from → picture and its four corners (or another app's
// progress file) → check → added.
import { useEffect, useMemo, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";

import { useT } from "../i18n";
import type { TranslationKey } from "../i18n/fr";
import {
  fetchGrid,
  fetchPatternDetail,
  fetchProgress,
  translateApiError,
  type ApiPaletteEntry,
} from "../lib/api";
import { base64ToBytes, decodeUint16Layer, unpackBitmap } from "../lib/codec";
import {
  analyseFile,
  analysePicture,
  fetchImportSources,
  placeFound,
  sendImportedProgress,
  type Corners,
  type FileResult,
  type ImportSource,
  type PictureResult,
  type PictureSource,
} from "../lib/shProgressImport";

interface Chart {
  name: string;
  width: number;
  height: number;
  full: Uint16Array;
  marked: Uint8Array;
  version: number;
  palette: ApiPaletteEntry[];
}

type Step = "source" | "picture" | "file" | "check" | "done";

const START_CORNERS: Corners = [
  [0.1, 0.1],
  [0.9, 0.1],
  [0.9, 0.9],
  [0.1, 0.9],
];
const CORNER_KEYS: TranslationKey[] = [
  "sh.progressImport.cornerTL",
  "sh.progressImport.cornerTR",
  "sh.progressImport.cornerBR",
  "sh.progressImport.cornerBL",
];
const LOUPE = 120;
const ZOOM = 4;

async function loadChart(patternId: string): Promise<Chart> {
  const [detail, grid, progress] = await Promise.all([
    fetchPatternDetail(patternId),
    fetchGrid(patternId),
    fetchProgress(patternId),
  ]);
  const size = detail.width * detail.height;
  return {
    name: detail.name,
    width: detail.width,
    height: detail.height,
    full: decodeUint16Layer(base64ToBytes(grid.layer_full)),
    marked: unpackBitmap(base64ToBytes(progress.bitmap), size),
    version: progress.version,
    palette: [...detail.palette].sort((a, b) => a.index_in_grid - b.index_in_grid),
  };
}

function clamp(value: number, low: number, high: number): number {
  return Math.min(high, Math.max(low, value));
}

function whole(text: string, low: number, high: number): number | null {
  const value = Number(text);
  return Number.isInteger(value) && value >= low && value <= high ? value : null;
}

export function ShProgressImport({
  patternId,
  onClose,
}: {
  patternId: string;
  onClose: (changed: boolean) => void;
}) {
  const t = useT();
  const [chart, setChart] = useState<Chart | null>(null);
  const [sources, setSources] = useState<ImportSource[]>([]);
  const [step, setStep] = useState<Step>("source");
  const [source, setSource] = useState<string>("screenshot");
  const [fileResult, setFileResult] = useState<FileResult | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [corners, setCorners] = useState<Corners>(START_CORNERS);
  const [selected, setSelected] = useState(0);
  const [dragging, setDragging] = useState(false);
  const [area, setArea] = useState({ fromRow: "1", toRow: "1", fromCol: "1", toCol: "1" });
  const [result, setResult] = useState<PictureResult | null>(null);
  const [shift, setShift] = useState({ rows: 0, cols: 0 });
  const [leaveOutUnsure, setLeaveOutUnsure] = useState(false);
  const [otherCounts, setOtherCounts] = useState<Record<number, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [added, setAdded] = useState<{ indices: number[]; version: number } | null>(null);
  const [undone, setUndone] = useState(false);
  const stageRef = useRef<HTMLDivElement>(null);
  const previewRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    let live = true;
    loadChart(patternId)
      .then((loaded) => {
        if (!live) return;
        setChart(loaded);
        setArea({
          fromRow: "1",
          toRow: String(loaded.height),
          fromCol: "1",
          toCol: String(loaded.width),
        });
      })
      .catch((caught: unknown) => live && setError(translateApiError(t, caught)));
    fetchImportSources()
      .then((list) => live && setSources(list))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [patternId, t]);

  useEffect(() => {
    if (file === null) return;
    const url = URL.createObjectURL(file);
    setImageUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const parsedArea = useMemo(() => {
    if (chart === null) return null;
    const fromRow = whole(area.fromRow, 1, chart.height);
    const toRow = whole(area.toRow, 1, chart.height);
    const fromCol = whole(area.fromCol, 1, chart.width);
    const toCol = whole(area.toCol, 1, chart.width);
    if (fromRow === null || toRow === null || fromCol === null || toCol === null) return null;
    if (toRow < fromRow || toCol < fromCol) return null;
    return { firstRow: fromRow - 1, firstCol: fromCol - 1, rows: toRow - fromRow + 1, cols: toCol - fromCol + 1 };
  }, [area, chart]);

  const found = useMemo(() => {
    if (result === null) return null;
    const cells = result.rows * result.cols;
    return {
      done: unpackBitmap(base64ToBytes(result.done), cells),
      unsure: unpackBitmap(base64ToBytes(result.unsure), cells),
    };
  }, [result]);

  const placement = useMemo(() => {
    if (chart === null || result === null || found === null) return null;
    return placeFound(found.done, found.unsure, result, shift, chart, leaveOutUnsure);
  }, [chart, result, found, shift, leaveOutUnsure]);

  // The checked area of the chart: found squares in full colour, the rest faded.
  useEffect(() => {
    const canvas = previewRef.current;
    if (canvas === null || chart === null || result === null || found === null) return;
    const cell = clamp(Math.floor(640 / Math.max(result.cols, result.rows)), 2, 16);
    canvas.width = result.cols * cell;
    canvas.height = result.rows * cell;
    const context = canvas.getContext("2d");
    if (context === null) return;
    const colours = new Map(chart.palette.map((entry) => [entry.index_in_grid, entry.rgb_hex]));
    context.fillStyle = "#ffffff";
    context.fillRect(0, 0, canvas.width, canvas.height);
    for (let r = 0; r < result.rows; r++) {
      for (let c = 0; c < result.cols; c++) {
        const row = result.first_row + r + shift.rows;
        const col = result.first_col + c + shift.cols;
        if (row < 0 || col < 0 || row >= chart.height || col >= chart.width) continue;
        const colour = chart.full[row * chart.width + col] ?? 0;
        if (colour === 0) continue;
        const local = r * result.cols + c;
        const isFound = found.done[local] === 1 && !(leaveOutUnsure && found.unsure[local] === 1);
        context.globalAlpha = isFound ? 1 : 0.18;
        context.fillStyle = colours.get(colour) ?? "#888888";
        context.fillRect(c * cell, r * cell, cell, cell);
        if (found.unsure[local] === 1 && cell >= 6) {
          context.globalAlpha = 1;
          context.fillStyle = "#ffffff";
          context.strokeStyle = "#000000";
          context.beginPath();
          context.arc(c * cell + cell / 2, r * cell + cell / 2, cell / 5, 0, Math.PI * 2);
          context.fill();
          context.stroke();
        }
      }
    }
    context.globalAlpha = 1;
  }, [chart, result, found, shift, leaveOutUnsure]);

  const pointToCorner = (event: ReactPointerEvent): void => {
    const stage = stageRef.current;
    if (stage === null) return;
    const box = stage.getBoundingClientRect();
    const x = clamp((event.clientX - box.left) / box.width, 0, 1);
    const y = clamp((event.clientY - box.top) / box.height, 0, 1);
    setCorners((current) => {
      const next = current.map((point) => [...point]) as Corners;
      next[selected] = [x, y];
      return next;
    });
  };

  const nudge = (dx: number, dy: number): void => {
    const stage = stageRef.current;
    const step = stage === null ? 0.002 : 1 / Math.max(stage.clientWidth, stage.clientHeight) / 2;
    setCorners((current) => {
      const next = current.map((point) => [...point]) as Corners;
      const [x, y] = next[selected] ?? [0.5, 0.5];
      next[selected] = [clamp(x + dx * step, 0, 1), clamp(y + dy * step, 0, 1)];
      return next;
    });
  };

  const analyse = async (): Promise<void> => {
    if (file === null || parsedArea === null) return;
    setBusy(true);
    setError(null);
    try {
      const answer = await analysePicture(patternId, file, source as PictureSource, corners, parsedArea);
      setResult(answer);
      setShift({ rows: answer.suggested_shift_rows, cols: answer.suggested_shift_cols });
      setStep("check");
    } catch (caught) {
      setError(translateApiError(t, caught));
    } finally {
      setBusy(false);
    }
  };

  const readFile = async (chosen: File): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      const answer = await analyseFile(patternId, chosen, source);
      setFileResult(answer);
      setResult(answer);
      setShift({ rows: 0, cols: 0 });
      setStep("check");
    } catch (caught) {
      setError(translateApiError(t, caught));
    } finally {
      setBusy(false);
    }
  };

  const importNow = async (): Promise<void> => {
    if (chart === null || placement === null || placement.toAdd.length === 0) return;
    setBusy(true);
    setError(null);
    try {
      const fresh = await fetchProgress(patternId);
      const answer = await sendImportedProgress(patternId, fresh.version, placement.toAdd, true, source);
      setAdded({ indices: placement.toAdd, version: answer.version });
      setStep("done");
    } catch (caught) {
      setError(translateApiError(t, caught));
    } finally {
      setBusy(false);
    }
  };

  const undo = async (): Promise<void> => {
    if (added === null) return;
    setBusy(true);
    setError(null);
    try {
      const fresh = await fetchProgress(patternId);
      await sendImportedProgress(patternId, fresh.version, added.indices, false, source);
      setUndone(true);
    } catch (caught) {
      setError(translateApiError(t, caught));
    } finally {
      setBusy(false);
    }
  };

  const fileSources = sources.filter((entry) => entry.kind === "file");
  const readyFiles = fileSources.filter((entry) => entry.available);
  const fromFile = step === "check" && fileResult !== null && result === fileResult;
  const [loupeX, loupeY] = corners[selected] ?? [0.5, 0.5];
  const stageBox = stageRef.current?.getBoundingClientRect();

  return (
    <div className="screen sh-progress-import">
      <div className="sh-progress-import-head">
        <h2 style={{ margin: 0 }}>{t("sh.progressImport.title")}</h2>
        <button type="button" className="btn btn-secondary" onClick={() => onClose(added !== null && !undone)}>
          {step === "done" ? t("sh.progressImport.backToChart") : t("sh.progressImport.cancel")}
        </button>
      </div>
      {chart !== null && <div className="text-muted" style={{ fontSize: 13 }}>{chart.name}</div>}
      {error !== null && (
        <p className="sh-editor-error" role="alert">
          {error}
        </p>
      )}

      {step === "source" && (
        <section className="sh-progress-import-step">
          <p>{t("sh.progressImport.sourceIntro")}</p>
          <div className="sh-action-tiles">
            {(["screenshot", "paper"] as const).map((id) => (
              <button
                key={id}
                type="button"
                className="sh-action-tile"
                onClick={() => {
                  setSource(id);
                  setFileResult(null);
                  setStep("picture");
                }}
              >
                <strong>{t(`sh.progressImport.source.${id}` as TranslationKey)}</strong>
                <span className="text-muted">{t(`sh.progressImport.source.${id}.hint` as TranslationKey)}</span>
              </button>
            ))}
            {readyFiles.map((entry) => (
              <button
                key={entry.id}
                type="button"
                className="sh-action-tile"
                onClick={() => {
                  setSource(entry.id);
                  setStep("file");
                }}
              >
                <strong>{t(`sh.progressImport.file.${entry.id}` as TranslationKey)}</strong>
                <span className="text-muted">{t(`sh.progressImport.file.${entry.id}.hint` as TranslationKey)}</span>
              </button>
            ))}
          </div>
          {fileSources.length > 0 && (
            <>
              <h3 style={{ marginBottom: 4 }}>{t("sh.progressImport.filesTitle")}</h3>
              <ul className="sh-progress-import-files">
                {fileSources.map((entry) => (
                  <li key={entry.id}>
                    {t(`sh.progressImport.app.${entry.id}` as TranslationKey)}
                    {!entry.available && (
                      <span className="tag tag-neutral" style={{ marginLeft: 8 }}>
                        {t("sh.progressImport.waitingForSamples")}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
              <p className="text-muted" style={{ fontSize: 13 }}>
                {t("sh.progressImport.filesHint")}
              </p>
            </>
          )}
        </section>
      )}

      {step === "file" && chart !== null && (
        <section className="sh-progress-import-step">
          <p>{t(`sh.progressImport.fileIntro.${source}` as TranslationKey)}</p>
          <label className="btn btn-primary" style={{ alignSelf: "flex-start" }} aria-disabled={busy}>
            {busy ? t("sh.progressImport.reading") : t("sh.progressImport.chooseFile")}
            <input
              type="file"
              hidden
              disabled={busy}
              onChange={(event) => {
                const chosen = event.target.files?.[0];
                event.target.value = "";
                if (chosen !== undefined) void readFile(chosen);
              }}
            />
          </label>
          <button type="button" className="btn btn-ghost" style={{ alignSelf: "flex-start" }} onClick={() => setStep("source")}>
            {t("sh.progressImport.back")}
          </button>
        </section>
      )}

      {step === "picture" && chart !== null && (
        <section className="sh-progress-import-step">
          <p>{t(`sh.progressImport.pictureIntro.${source}` as TranslationKey)}</p>
          <label className="btn btn-secondary" style={{ alignSelf: "flex-start" }}>
            {file === null ? t("sh.progressImport.choosePicture") : t("sh.progressImport.otherPicture")}
            <input
              type="file"
              accept="image/*"
              hidden
              onChange={(event) => {
                const chosen = event.target.files?.[0];
                if (chosen !== undefined) {
                  setFile(chosen);
                  setCorners(START_CORNERS);
                  setSelected(0);
                }
              }}
            />
          </label>
          {imageUrl !== null && (
            <>
              <p className="text-muted" style={{ fontSize: 13, margin: 0 }}>
                {t("sh.progressImport.cornersHint")}
              </p>
              <div
                className="sh-progress-import-stage"
                ref={stageRef}
                onPointerMove={(event) => dragging && pointToCorner(event)}
                onPointerUp={() => setDragging(false)}
                onPointerCancel={() => setDragging(false)}
              >
                <img src={imageUrl} alt={t("sh.progressImport.pictureAlt")} draggable={false} />
                <svg viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden="true">
                  <polygon
                    points={corners.map(([x, y]) => `${x},${y}`).join(" ")}
                    fill="rgba(80,140,255,0.12)"
                    stroke="#2a6df4"
                    strokeWidth={0.003}
                    vectorEffect="non-scaling-stroke"
                  />
                </svg>
                {corners.map(([x, y], index) => (
                  <button
                    key={index}
                    type="button"
                    className="sh-progress-import-handle"
                    aria-label={t(CORNER_KEYS[index] ?? "sh.progressImport.cornerTL")}
                    aria-pressed={selected === index}
                    style={{ left: `${x * 100}%`, top: `${y * 100}%` }}
                    onPointerDown={(event) => {
                      event.preventDefault();
                      event.currentTarget.parentElement?.setPointerCapture(event.pointerId);
                      setSelected(index);
                      setDragging(true);
                    }}
                    onClick={() => setSelected(index)}
                  />
                ))}
                {dragging && stageBox !== undefined && (
                  <div
                    className="sh-progress-import-loupe"
                    style={{
                      width: LOUPE,
                      height: LOUPE,
                      left: loupeX > 0.5 ? 8 : undefined,
                      right: loupeX <= 0.5 ? 8 : undefined,
                      backgroundImage: `url(${imageUrl})`,
                      backgroundSize: `${stageBox.width * ZOOM}px ${stageBox.height * ZOOM}px`,
                      backgroundPosition: `${LOUPE / 2 - loupeX * stageBox.width * ZOOM}px ${
                        LOUPE / 2 - loupeY * stageBox.height * ZOOM
                      }px`,
                    }}
                  />
                )}
              </div>
              <div className="sh-progress-import-nudge" role="group" aria-label={t("sh.progressImport.nudge")}>
                <span className="text-muted" style={{ fontSize: 13 }}>
                  {t(CORNER_KEYS[selected] ?? "sh.progressImport.cornerTL")}
                </span>
                <button type="button" className="btn btn-secondary" aria-label={t("sh.progressImport.nudgeLeft")} onClick={() => nudge(-1, 0)}>←</button>
                <button type="button" className="btn btn-secondary" aria-label={t("sh.progressImport.nudgeUp")} onClick={() => nudge(0, -1)}>↑</button>
                <button type="button" className="btn btn-secondary" aria-label={t("sh.progressImport.nudgeDown")} onClick={() => nudge(0, 1)}>↓</button>
                <button type="button" className="btn btn-secondary" aria-label={t("sh.progressImport.nudgeRight")} onClick={() => nudge(1, 0)}>→</button>
              </div>
              <fieldset className="sh-progress-import-area">
                <legend>{t("sh.progressImport.areaTitle")}</legend>
                <p className="text-muted" style={{ fontSize: 13, margin: "0 0 8px" }}>
                  {t("sh.progressImport.areaHint")}
                </p>
                {(
                  [
                    ["fromRow", "sh.progressImport.fromRow"],
                    ["toRow", "sh.progressImport.toRow"],
                    ["fromCol", "sh.progressImport.fromCol"],
                    ["toCol", "sh.progressImport.toCol"],
                  ] as const
                ).map(([key, label]) => (
                  <label key={key} className="sh-create-field">
                    <span>{t(label)}</span>
                    <input
                      className="input"
                      inputMode="numeric"
                      value={area[key]}
                      onChange={(event) => setArea({ ...area, [key]: event.target.value })}
                    />
                  </label>
                ))}
                {parsedArea === null && (
                  <p className="sh-editor-error">
                    {t("sh.progressImport.areaInvalid", { rows: chart.height, cols: chart.width })}
                  </p>
                )}
              </fieldset>
              <div className="sh-button-row">
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={busy || parsedArea === null}
                  onClick={() => void analyse()}
                >
                  {busy ? t("sh.progressImport.finding") : t("sh.progressImport.find")}
                </button>
              </div>
            </>
          )}
          <button type="button" className="btn btn-ghost" style={{ alignSelf: "flex-start" }} onClick={() => setStep("source")}>
            {t("sh.progressImport.back")}
          </button>
        </section>
      )}

      {step === "check" && chart !== null && result !== null && placement !== null && (
        <section className="sh-progress-import-step">
          <p>
            {t("sh.progressImport.foundSummary", {
              found: placement.toAdd.length + placement.alreadyMarked,
              add: placement.toAdd.length,
              already: placement.alreadyMarked,
            })}
          </p>
          {fromFile && fileResult.first_stitched !== null && fileResult.last_stitched !== null && (
            <p className="text-muted" style={{ fontSize: 13, margin: 0 }}>
              {t("sh.progressImport.fileDates", { first: fileResult.first_stitched, last: fileResult.last_stitched })}
            </p>
          )}
          {fromFile && fileResult.unmarked > 0 && (
            <p className="text-muted" style={{ fontSize: 13, margin: 0 }}>
              {t("sh.progressImport.fileUnmarked", { count: fileResult.unmarked })}
            </p>
          )}
          {fromFile && fileResult.other_parts && (
            <p className="text-muted" style={{ fontSize: 13, margin: 0 }}>
              {t("sh.progressImport.fileOtherParts")}
            </p>
          )}
          {(result.suggested_shift_rows !== 0 || result.suggested_shift_cols !== 0) && (
            <p className="text-muted" style={{ fontSize: 13 }}>
              {t("sh.progressImport.shiftSuggested")}
            </p>
          )}
          <canvas ref={previewRef} className="sh-progress-import-preview" aria-label={t("sh.progressImport.previewAlt")} />
          <p className="text-muted" style={{ fontSize: 13, margin: 0 }}>
            {t("sh.progressImport.previewHint")}
          </p>
          {!fromFile && (
          <div className="sh-progress-import-nudge" role="group" aria-label={t("sh.progressImport.shiftTitle")}>
            <span style={{ fontSize: 14 }}>
              {t("sh.progressImport.shiftNow", { rows: shift.rows, cols: shift.cols })}
            </span>
            <button type="button" className="btn btn-secondary" aria-label={t("sh.progressImport.shiftUp")} onClick={() => setShift({ ...shift, rows: shift.rows - 1 })}>↑</button>
            <button type="button" className="btn btn-secondary" aria-label={t("sh.progressImport.shiftDown")} onClick={() => setShift({ ...shift, rows: shift.rows + 1 })}>↓</button>
            <button type="button" className="btn btn-secondary" aria-label={t("sh.progressImport.shiftLeft")} onClick={() => setShift({ ...shift, cols: shift.cols - 1 })}>←</button>
            <button type="button" className="btn btn-secondary" aria-label={t("sh.progressImport.shiftRight")} onClick={() => setShift({ ...shift, cols: shift.cols + 1 })}>→</button>
          </div>
          )}
          {placement.offChart > 0 && (
            <p className="text-muted" style={{ fontSize: 13 }}>
              {t("sh.progressImport.offChart", { count: placement.offChart })}
            </p>
          )}
          {result.unsure_count > 0 && (
            <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 14 }}>
              <input
                type="checkbox"
                checked={leaveOutUnsure}
                onChange={(event) => setLeaveOutUnsure(event.target.checked)}
              />
              {t("sh.progressImport.leaveOutUnsure", { count: result.unsure_count })}
            </label>
          )}
          <h3 style={{ marginBottom: 0 }}>{t("sh.progressImport.countsTitle")}</h3>
          <p className="text-muted" style={{ fontSize: 13, margin: 0 }}>
            {t("sh.progressImport.countsHint")}
          </p>
          <table className="table sh-progress-import-counts">
            <thead>
              <tr>
                <th>{t("sh.progressImport.thread")}</th>
                <th>{t("sh.progressImport.foundHere")}</th>
                <th>{t("sh.progressImport.otherApp")}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {chart.palette
                .filter((entry) => (placement.perColour.get(entry.index_in_grid) ?? 0) > 0 || otherCounts[entry.index_in_grid])
                .map((entry) => {
                  const here = placement.perColour.get(entry.index_in_grid) ?? 0;
                  const typed = otherCounts[entry.index_in_grid] ?? "";
                  const other = typed === "" ? null : Number(typed);
                  return (
                    <tr key={entry.index_in_grid}>
                      <td>
                        <span className="swatch" style={{ background: entry.rgb_hex, display: "inline-block", width: 14, height: 14, marginRight: 6, verticalAlign: "middle" }} />
                        {entry.brand} {entry.code}
                      </td>
                      <td className="num">{here}</td>
                      <td>
                        <input
                          className="input"
                          inputMode="numeric"
                          style={{ width: 80 }}
                          aria-label={t("sh.progressImport.otherAppFor", { code: entry.code })}
                          value={typed}
                          onChange={(event) =>
                            setOtherCounts({ ...otherCounts, [entry.index_in_grid]: event.target.value.replace(/\D/g, "") })
                          }
                        />
                      </td>
                      <td>
                        {other === null
                          ? ""
                          : other === here
                            ? `✓ ${t("sh.progressImport.match")}`
                            : t("sh.progressImport.mismatch", { difference: here - other > 0 ? `+${here - other}` : here - other })}
                      </td>
                    </tr>
                  );
                })}
            </tbody>
          </table>
          <div className="sh-button-row">
            <button type="button" className="btn btn-secondary" onClick={() => setStep(fromFile ? "file" : "picture")}>
              {t("sh.progressImport.back")}
            </button>
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy || placement.toAdd.length === 0}
              onClick={() => void importNow()}
            >
              {t("sh.progressImport.add", { count: placement.toAdd.length })}
            </button>
          </div>
        </section>
      )}

      {step === "done" && added !== null && (
        <section className="sh-progress-import-step">
          <p role="status">
            {undone
              ? t("sh.progressImport.undone")
              : t("sh.progressImport.added", { count: added.indices.length })}
          </p>
          <p className="text-muted" style={{ fontSize: 13 }}>
            {t("sh.progressImport.notToday")}
          </p>
          <div className="sh-button-row">
            {!undone && (
              <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => void undo()}>
                {t("sh.progressImport.undo")}
              </button>
            )}
            <button type="button" className="btn btn-primary" onClick={() => onClose(true)}>
              {t("sh.progressImport.backToChart")}
            </button>
          </div>
        </section>
      )}
    </div>
  );
}
