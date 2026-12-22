import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type PointerEvent as ReactPointerEvent,
} from "react";

import { ImportGridPainter, StitchTypeBar } from "../components/ImportGridPainter";
import { SourcePreview } from "../components/SourcePreview";
import { BackIcon, UploadIcon } from "../components/Icons";
import { PatternThumbnail } from "../components/PatternThumbnail";
import { HelpButton } from "../components/ShHelp";
import { useT } from "../i18n";
import { useWideLayout } from "../lib/hooks";
import { unresolvedUncertainCells } from "../lib/importFills";
import {
  commitImport,
  CHART_FILE_PATTERN,
  createImport,
  importChartFile,
  type ApiChartImport,
  createRecipe,
  extractImport,
  fetchImport,
  importPagePreviewUrl,
  patchImportConfig,
  type ApiImportConfigPatch,
  translateApiError,
  translateDetectionWarning,
  type ApiImportConfig,
  type ApiImportFillZone,
  type ApiImportStitch,
  type ApiImportJob,
  type ApiImportPaletteEntry,
} from "../lib/api";
import { patternFromImportPreview } from "../lib/mappers";
import { ShPhotoGroups } from "../components/ShPhotoGroups"; // StitchHaven (ADR 0023)
import { ShPhotoKeyImport } from "../components/ShPhotoKeyImport"; // StitchHaven (ADR 0022)
import { ShPhotoParts } from "../components/ShPhotoParts"; // StitchHaven (ADR 0024)
import { ShPatternKeeperImport } from "../components/ShPatternKeeperImport"; // StitchHaven (ADR 0018)
import { ShWatchFolder } from "../components/ShWatchFolder"; // StitchHaven (ADR 0033)
import { useImportPainter } from "../state/useImportPainter";

type Edge = "left" | "top" | "right" | "bottom";
interface Crop {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

const STEP_COUNT = 4;
const MAX_INSET = 45;
const DEFAULT_CROP: Crop = { left: 4, top: 4, right: 4, bottom: 4 };

/** Starting palette, purely so the painting step does not open empty. */
function nextPaletteEntry(existing: readonly ApiImportPaletteEntry[]): ApiImportPaletteEntry {
  const hues = ["#8a5b9b", "#b35b6b", "#5b8f6f", "#5b7bb3", "#b38a5b", "#5b5b5b"];
  const hex = hues[existing.length % hues.length] ?? "#5b5b5b";
  return { code: "", name: "", rgb_hex: hex, symbol_key: String((existing.length % 9) + 1) };
}

interface ImportScreenProps {
  onCancel: () => void;
  onFinish: (patternId: string) => void;
}

/**
 * A palette row as edited in the wizard: the API entry, plus — on the client
 * only — the PDF symbol a typed one replaced, so it can be restored (issue
 * #42). Never sent to the server (`paletteForApi`).
 */
type PaletteRow = ApiImportPaletteEntry & { pdf_symbol_svg?: string };

function paletteForApi(palette: readonly PaletteRow[]): ApiImportPaletteEntry[] {
  return palette.map(({ pdf_symbol_svg: _original, ...entry }) => entry);
}

export function ImportScreen({ onCancel, onFinish }: ImportScreenProps) {
  const t = useT();
  const wide = useWideLayout();

  const [step, setStep] = useState(1);
  const [job, setJob] = useState<ApiImportJob | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);

  // An independent crop per page — see `import.crop.hint` and
  // `backend/app/schemas.py::ImportConfig.crop_by_page`: one page may contain
  // the legend, another the grid, so a single crop imposed on every page
  // would make no sense.
  const [cropByPage, setCropByPage] = useState<Record<number, Crop>>({});
  const [page, setPage] = useState(1);
  /** Phone layout only: the imported file is shown on demand (issue #40). */
  const [showSource, setShowSource] = useState(false);
  const [cropHelpOpen, setCropHelpOpen] = useState(false);
  const [columns, setColumns] = useState<string>("");
  const [rows, setRows] = useState<string>("");
  const [palette, setPalette] = useState<PaletteRow[]>([]);
  // Row whose symbol field has just replaced a PDF symbol: focused right away.
  const [focusSymbolIndex, setFocusSymbolIndex] = useState<number | null>(null);
  const [fills, setFills] = useState<ApiImportFillZone[]>([]);
  const [detectedCells, setDetectedCells] = useState<number[] | null>(null);
  const [uncertainCells, setUncertainCells] = useState<number[] | null>(null);
  const [detectedHalf, setDetectedHalf] = useState<number[] | null>(null);
  const [detectedQuarter, setDetectedQuarter] = useState<number[] | null>(null);
  const [detection, setDetection] = useState<ApiImportJob["detection"]>(null);
  const [activeIndex, setActiveIndex] = useState(1);
  // Stitch type the brush paints (issue #41).
  const [stitch, setStitch] = useState<ApiImportStitch>("full");

  const [name, setName] = useState("");
  const [fabricCount, setFabricCount] = useState("14");
  const [preview, setPreview] = useState<ApiImportJob["preview"] | null>(null);
  const [committing, setCommitting] = useState(false);
  const [commitError, setCommitError] = useState<string | null>(null);
  const [saveAsRecipe, setSaveAsRecipe] = useState(false);
  const [recipeLabel, setRecipeLabel] = useState("");
  const [recipeError, setRecipeError] = useState<string | null>(null);

  const stageRef = useRef<HTMLDivElement>(null);
  const dragEdgeRef = useRef<Edge | null>(null);
  /** Becomes `true` as soon as the user types their own dimensions — no
   * detection poll may then overwrite their input. */
  const manualEditRef = useRef(false);
  /** Same principle as `manualEditRef`, but for the fabric count alone
   * (Lot 9) — the two are independent: correcting the dimensions must not
   * freeze the detected fabric count, and vice versa. */
  const manualFabricEditRef = useRef(false);

  const stepLabels = [
    t("import.step.file"),
    t("import.step.crop"),
    t("import.step.palette"),
    t("import.step.recap"),
  ];

  const applyConfig = (config: ApiImportConfig): void => {
    setCropByPage(
      Object.fromEntries(
        Object.entries(config.crop_by_page).map(([pageNumber, pageCrop]) => [
          Number(pageNumber),
          pageCrop,
        ]),
      ),
    );
    if (config.columns !== null) setColumns(String(config.columns));
    if (config.rows !== null) setRows(String(config.rows));
    setPalette(config.palette);
    setFills(config.fills);
    setDetectedCells(config.detected_cells);
    setUncertainCells(config.uncertain_cells);
    setDetectedHalf(config.detected_half);
    setDetectedQuarter(config.detected_quarter);
    if (!manualFabricEditRef.current && config.detected_fabric_count !== null) {
      setFabricCount(String(config.detected_fabric_count));
    }
  };

  const upload = async (file: File): Promise<void> => {
    setUploading(true);
    setUploadError(null);
    try {
      // StitchHaven (phase 0.3): chart files skip the PDF wizard.
      if (CHART_FILE_PATTERN.test(file.name)) {
        setChartResult(await importChartFile(file));
        return;
      }
      const created = await createImport(file);
      startJob(created, file.name);
    } catch (error) {
      setUploadError(translateApiError(t, error));
    } finally {
      setUploading(false);
    }
  };

  // StitchHaven (ADR 0033): an upload and a chart from the watch folder start alike.
  const startJob = (created: ApiImportJob, fileName: string): void => {
    manualEditRef.current = false;
    manualFabricEditRef.current = false;
    setJob(created);
    applyConfig(created.config);
    setDetection(created.detection);
    setName((fileName.split("/").pop() ?? fileName).replace(/\.(pdf|png|jpe?g)$/i, ""));
    setPage(1);
    setStep(2);
  };

  const openWatched = async (jobId: string, fileName: string): Promise<void> => {
    setUploadError(null);
    try {
      startJob(await fetchImport(jobId), fileName);
    } catch (error) {
      setUploadError(translateApiError(t, error));
    }
  };

  // Automatic detection (Lot 4): runs as a background task on the server —
  // poll until it has finished, never overwriting manual input that has
  // already started (`manualEditRef`).
  useEffect(() => {
    if (job === null || !job.detecting) return;
    const jobId = job.id;
    let cancelled = false;
    const timer = setInterval(() => {
      void fetchImport(jobId).then((updated) => {
        if (cancelled) return;
        setJob(updated);
        if (!manualEditRef.current) {
          applyConfig(updated.config);
          setDetection(updated.detection);
        }
      });
    }, 1200);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job?.id, job?.detecting]);

  const [chartResult, setChartResult] = useState<ApiChartImport | null>(null);

  const onFileChosen = (event: ChangeEvent<HTMLInputElement>): void => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (file !== undefined) void upload(file);
  };

  const startDrag = (edge: Edge) => (event: ReactPointerEvent<HTMLDivElement>) => {
    event.stopPropagation();
    dragEdgeRef.current = edge;
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const onPointerMove = useCallback(
    (event: ReactPointerEvent<HTMLDivElement>) => {
      const edge = dragEdgeRef.current;
      const stage = stageRef.current;
      if (edge === null || stage === null) return;

      const box = stage.getBoundingClientRect();
      const x = ((event.clientX - box.left) / box.width) * 100;
      const y = ((event.clientY - box.top) / box.height) * 100;
      const clamp = (value: number): number => Math.max(0, Math.min(MAX_INSET, value));

      setCropByPage((current) => {
        const currentCrop = current[page] ?? DEFAULT_CROP;
        const nextCrop = (() => {
          switch (edge) {
            case "left":
              return { ...currentCrop, left: clamp(x) };
            case "right":
              return { ...currentCrop, right: clamp(100 - x) };
            case "top":
              return { ...currentCrop, top: clamp(y) };
            case "bottom":
              return { ...currentCrop, bottom: clamp(100 - y) };
          }
        })();
        return { ...current, [page]: nextCrop };
      });
    },
    [page],
  );

  const endDrag = useCallback(() => {
    dragEdgeRef.current = null;
  }, []);

  const crop = cropByPage[page] ?? DEFAULT_CROP;
  const centerX = `${crop.left + (100 - crop.left - crop.right) / 2}%`;
  const centerY = `${crop.top + (100 - crop.top - crop.bottom) / 2}%`;

  const columnsValue = Number.parseInt(columns, 10);
  const rowsValue = Number.parseInt(rows, 10);
  const dimensionsValid =
    Number.isFinite(columnsValue) && columnsValue > 0 && Number.isFinite(rowsValue) && rowsValue > 0;

  // Edits are saved in the background (on blur, after each painted area)
  // without waiting for the answer — but always in order, one after the
  // other, and the steps that read the saved configuration back (`extract`,
  // `commit`) first wait for the last one. Without this, an edit made just
  // before "Continue" was lost: `extract` reads the whole job, takes a while
  // to recompute the preview of a large grid, then writes it all back,
  // overwriting a save that landed in between (issue #42).
  const configSaveRef = useRef<Promise<void>>(Promise.resolve());
  const saveConfig = (jobId: string, patch: ApiImportConfigPatch): Promise<void> => {
    const next = configSaveRef.current
      .then(() => patchImportConfig(jobId, patch))
      .then(
        () => undefined,
        // Best effort, as before: a failed save must not block the next ones.
        () => undefined,
      );
    configSaveRef.current = next;
    return next;
  };

  const goToPalette = async (): Promise<void> => {
    if (job === null || !dimensionsValid) return;
    const cropByPageForApi = Object.fromEntries(
      Object.entries(cropByPage).map(([pageNumber, pageCrop]) => [String(pageNumber), pageCrop]),
    );
    const updated = await patchImportConfig(job.id, {
      crop_by_page: cropByPageForApi,
      columns: columnsValue,
      rows: rowsValue,
    });
    setJob(updated);
    setStep(3);
  };

  // Filtered to the current range: `uncertainCells` refers to the dimensions
  // at detection time, stale as soon as the user types others by hand before
  // the next server round trip (same risk as `detectedCells`, see
  // `applyFillsLocal` on the painting side). Cells already painted over by
  // hand are dropped too: a manual correction resolves the doubt (#46).
  const uncertainCellsSet = useMemo(() => {
    if (uncertainCells === null || !dimensionsValid) return null;
    const filtered = unresolvedUncertainCells(columnsValue, rowsValue, uncertainCells, fills);
    return filtered.length > 0 ? new Set(filtered) : null;
  }, [uncertainCells, dimensionsValid, columnsValue, rowsValue, fills]);

  const painter = useImportPainter(
    dimensionsValid ? columnsValue : 0,
    dimensionsValid ? rowsValue : 0,
    palette.map((entry) => ({
      code: entry.blend_code ? `${entry.code} + ${entry.blend_code}` : entry.code, // StitchHaven (ADR 0021)
      name: entry.name,
      hex: entry.rgb_hex,
      symbol: entry.symbol_key,
      ...(entry.symbol_svg !== null &&
        entry.symbol_svg !== undefined && { symbolSvg: entry.symbol_svg }),
    })),
    fills,
    (nextFills) => {
      setFills(nextFills);
      if (job !== null) void saveConfig(job.id, { fills: nextFills });
    },
    name,
    { full: detectedCells, half: detectedHalf, quarter: detectedQuarter },
  );

  const addPaletteEntry = (): void => {
    const next = [...palette, nextPaletteEntry(palette)];
    setPalette(next);
    setActiveIndex(next.length);
    if (job !== null) void saveConfig(job.id, { palette: paletteForApi(next) });
  };

  const updatePaletteEntry = (index: number, patch: Partial<ApiImportPaletteEntry>): void => {
    const next = palette.map((entry, i) => (i === index ? { ...entry, ...patch } : entry));
    setPalette(next);
  };

  const commitPaletteEdits = (): void => {
    if (job !== null) void saveConfig(job.id, { palette: paletteForApi(palette) });
  };

  const removePaletteEntry = (index: number): void => {
    const next = palette.filter((_, i) => i !== index);
    setPalette(next);
    if (activeIndex > next.length) setActiveIndex(Math.max(1, next.length));
    if (job !== null) void saveConfig(job.id, { palette: paletteForApi(next) });
  };

  // A symbol cut out of the PDF can be replaced by one typed by hand (issue
  // #42): without `symbol_svg`, the text key (`symbol_key`) is what gets
  // drawn, here and in the created pattern. The PDF symbol is kept aside so it
  // can be restored for as long as the wizard is open.
  const replacePdfSymbol = (index: number): void => {
    const next = palette.map((entry, i) =>
      i === index && entry.symbol_svg != null
        ? { ...entry, symbol_svg: null, pdf_symbol_svg: entry.symbol_svg }
        : entry,
    );
    setPalette(next);
    setFocusSymbolIndex(index);
    if (job !== null) void saveConfig(job.id, { palette: paletteForApi(next) });
  };

  const restorePdfSymbol = (index: number): void => {
    const next = palette.map((entry, i) => {
      if (i !== index || entry.pdf_symbol_svg === undefined) return entry;
      const { pdf_symbol_svg: original, ...rest } = entry;
      return { ...rest, symbol_svg: original };
    });
    setPalette(next);
    if (job !== null) void saveConfig(job.id, { palette: paletteForApi(next) });
  };

  const goToRecap = async (): Promise<void> => {
    if (job === null) return;
    await configSaveRef.current;
    const updated = await extractImport(job.id);
    setJob(updated);
    setPreview(updated.preview);
    setStep(4);
  };

  const finish = async (): Promise<void> => {
    if (job === null || name.trim() === "") return;
    setCommitting(true);
    setCommitError(null);
    setRecipeError(null);
    try {
      if (saveAsRecipe && recipeLabel.trim() !== "") {
        try {
          await createRecipe(job.id, recipeLabel.trim());
        } catch (error) {
          // A failed recipe must never prevent creating the pattern — it is a
          // convenience for next time, not a required step.
          setRecipeError(translateApiError(t, error));
        }
      }
      const fabric = Number.parseInt(fabricCount, 10);
      await configSaveRef.current;
      const response = await commitImport(job.id, {
        name: name.trim(),
        ...(Number.isFinite(fabric) && fabric > 0 && { fabric_count: fabric }),
      });
      onFinish(response.pattern_id);
    } catch (error) {
      setCommitError(translateApiError(t, error));
    } finally {
      setCommitting(false);
    }
  };

  const previewPattern = preview !== null ? patternFromImportPreview(preview, name) : null;

  return (
    <div style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column" }}>
      <div style={{ flex: "none", padding: "18px 20px 14px" }}>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
            marginBottom: 14,
          }}
        >
          <h3 style={{ margin: 0 }}>{t("import.title")}</h3>
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <HelpButton topic="import" />
            <button type="button" className="btn btn-ghost" style={{ minHeight: 44 }} onClick={onCancel}>
              {t("import.cancel")}
            </button>
          </div>
        </div>

        <ol style={{ display: "flex", gap: 8, listStyle: "none", margin: 0, padding: 0 }}>
          {stepLabels.map((label, index) => {
            const position = index + 1;
            const reached = position <= step;
            return (
              <li key={label} style={{ flex: 1, display: "flex", flexDirection: "column", gap: 6 }}>
                <div
                  style={{
                    height: 6,
                    borderRadius: 999,
                    background: reached
                      ? "var(--color-accent)"
                      : "color-mix(in srgb, var(--color-text) 14%, transparent)",
                  }}
                />
                <div
                  style={{
                    fontSize: 11,
                    color:
                      position === step
                        ? "var(--color-accent)"
                        : "color-mix(in srgb, var(--color-text) 55%, transparent)",
                  }}
                >
                  {label}
                </div>
              </li>
            );
          })}
        </ol>
      </div>

      <div style={{ flex: 1, minHeight: 0, overflow: "auto", padding: "6px 20px 20px" }}>
        {step === 1 && chartResult !== null && (
          <div
            style={{
              display: "flex",
              flexDirection: "column",
              gap: 12,
              padding: 20,
              borderRadius: 26,
              background: "var(--color-surface)",
            }}
          >
            <div style={{ fontFamily: "var(--font-heading)", fontSize: 19 }}>
              {t("sh.import.chart.done", { name: chartResult.name })}
            </div>
            <div className="text-muted" style={{ fontSize: 13 }}>
              {t("sh.import.chart.size", {
                width: chartResult.width,
                height: chartResult.height,
                colours: chartResult.colours,
              })}
            </div>
            {chartResult.warnings.length > 0 && (
              <div>
                <div style={{ fontWeight: 600, fontSize: 14 }}>{t("sh.import.chart.warnings")}</div>
                <ul style={{ margin: "6px 0 0", paddingLeft: 20, fontSize: 13 }}>
                  {chartResult.warnings.map((warning) => (
                    <li key={warning}>{warning}</li>
                  ))}
                </ul>
              </div>
            )}
            <button
              type="button"
              className="btn btn-primary"
              style={{ minHeight: 44 }}
              onClick={() => onFinish(chartResult.pattern_id)}
            >
              {t("sh.import.chart.open")}
            </button>
          </div>
        )}

        {step === 1 && chartResult === null && (
          <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            <div className="dropzone">
              <UploadIcon size={40} />
              <div style={{ fontFamily: "var(--font-heading)", fontSize: 19, margin: "12px 0 6px" }}>
                {t("import.drop.title")}
              </div>
              <p className="text-muted" style={{ fontSize: 13, maxWidth: "34ch", margin: "0 auto 16px" }}>
                {t("import.drop.hint")}
              </p>
              <label className="btn btn-secondary" style={{ minHeight: 44, padding: "0 18px" }}>
                {uploading ? t("import.drop.uploading") : t("import.drop.choose")}
                <input
                  type="file"
                  accept="application/pdf,image/png,image/jpeg,.oxs,.xml,.pat,.xsd,.stitchhaven"
                  style={{ display: "none" }}
                  disabled={uploading}
                  onChange={onFileChosen}
                />
              </label>
            </div>
            {uploadError !== null && (
              <p className="tag tag-accent" style={{ margin: 0 }}>
                {t("import.drop.error", { message: uploadError })}
              </p>
            )}
            <ShWatchFolder onOpen={(jobId, file) => void openWatched(jobId, file)} />
          </div>
        )}

        {step === 2 && job !== null && (
          <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <div className="text-muted" style={{ fontSize: 13 }}>
              {job.detecting
                ? t("import.crop.hintDetecting")
                : detectedCells !== null
                  ? t("import.crop.hintDetected")
                  : t("import.crop.hint")}
            </div>

            {/* What an imprecise frame or a misaligned image changes, and when
                no frame can fit the grid (issue #54) — manual path only: a file
                recognised automatically does not depend on the frame. */}
            {!job.detecting && detectedCells === null && (
              <details
                className="crop-help"
                open={cropHelpOpen}
                onToggle={(event) => setCropHelpOpen(event.currentTarget.open)}
              >
                <summary>{t("import.crop.help.title")}</summary>
                {/* Rendered only once opened: closed, the step stays as short
                    as before, and its words never mix with the step's own. */}
                {cropHelpOpen && (
                  <>
                    <p>{t("import.crop.help.loose")}</p>
                    <p>{t("import.crop.help.seam")}</p>
                    <p>{t("import.crop.help.impossible")}</p>
                  </>
                )}
              </details>
            )}

            {job.applied_recipe !== null && (
              <div
                className="tag tag-accent"
                style={{ margin: 0, alignSelf: "flex-start" }}
              >
                {t("import.detection.recipeApplied", { label: job.applied_recipe.label })}
              </div>
            )}

            {detection !== null && (
              <div
                style={{
                  padding: "12px 16px",
                  borderRadius: 18,
                  background: "var(--color-surface)",
                  display: "flex",
                  flexDirection: "column",
                  gap: 6,
                }}
              >
                <div style={{ fontSize: 13, fontWeight: 600 }}>
                  {t("import.detection.title", {
                    type: detection.grid_type,
                    confidence: Math.round(detection.confidence * 100),
                  })}
                </div>
                <div className="text-muted" style={{ fontSize: 12 }}>
                  {t("import.detection.hint")}
                </div>
                {detectedCells !== null && job.page_count > 1 && (
                  <div className="text-muted" style={{ fontSize: 12 }}>
                    {t("import.detection.multiPage", { pageCount: job.page_count })}
                  </div>
                )}
                {detection.warnings.map((warning, index) => (
                  <div key={index} className="text-faint" style={{ fontSize: 11 }}>
                    ⚠ {translateDetectionWarning(t, warning)}
                  </div>
                ))}
              </div>
            )}

            {job.page_count > 1 && (
              <div style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 14 }}>
                <button
                  type="button"
                  className="btn btn-icon btn-ghost"
                  aria-label={t("import.crop.prevPage")}
                  disabled={page <= 1}
                  onClick={() => setPage((current) => Math.max(1, current - 1))}
                >
                  <BackIcon size={18} />
                </button>
                <span className="text-muted num" style={{ fontSize: 13, minWidth: "10ch", textAlign: "center" }}>
                  {t("import.crop.page", { page, total: job.page_count })}
                </span>
                <button
                  type="button"
                  className="btn btn-icon btn-ghost"
                  aria-label={t("import.crop.nextPage")}
                  disabled={page >= job.page_count}
                  onClick={() => setPage((current) => Math.min(job.page_count, current + 1))}
                >
                  <span style={{ display: "inline-flex", transform: "scaleX(-1)" }}>
                    <BackIcon size={18} />
                  </span>
                </button>
              </div>
            )}

            <div
              ref={stageRef}
              className="crop-stage edit-area"
              onPointerMove={onPointerMove}
              onPointerUp={endDrag}
              onPointerLeave={endDrag}
            >
              <img
                key={page}
                src={importPagePreviewUrl(job.id, page)}
                alt=""
                style={{ width: "100%", height: "100%", objectFit: "contain", display: "block" }}
              />
              {detectedCells === null && !job.detecting && (
                <>
                  <div
                    style={{
                      position: "absolute",
                      left: `${crop.left}%`,
                      top: `${crop.top}%`,
                      right: `${crop.right}%`,
                      bottom: `${crop.bottom}%`,
                      border: "2px solid var(--color-accent)",
                      borderRadius: 6,
                      boxShadow: "0 0 0 9999px rgba(20, 16, 12, 0.44)",
                    }}
                  />
                  {(["top", "bottom", "left", "right"] as const).map((edge) => (
                    <div
                      key={edge}
                      className="crop-handle"
                      onPointerDown={startDrag(edge)}
                      style={{
                        ...(edge === "top" || edge === "bottom"
                          ? { left: centerX, width: 64, height: 44, cursor: "ns-resize" }
                          : { top: centerY, width: 44, height: 64, cursor: "ew-resize" }),
                        ...(edge === "top" && {
                          top: `${crop.top}%`,
                          transform: "translate(-50%, -50%)",
                        }),
                        ...(edge === "bottom" && {
                          bottom: `${crop.bottom}%`,
                          transform: "translate(-50%, 50%)",
                        }),
                        ...(edge === "left" && {
                          left: `${crop.left}%`,
                          transform: "translate(-50%, -50%)",
                        }),
                        ...(edge === "right" && {
                          right: `${crop.right}%`,
                          transform: "translate(50%, -50%)",
                        }),
                      }}
                    >
                      <span
                        style={
                          edge === "top" || edge === "bottom"
                            ? { width: 52, height: 8 }
                            : { width: 8, height: 52 }
                        }
                      />
                    </div>
                  ))}
                </>
              )}
              {job.detecting && (
                <div className="crop-stage-loading">
                  <div className="spinner" role="status" aria-label={t("import.detection.running")} />
                  <div style={{ fontSize: 13 }}>{t("import.detection.running")}</div>
                </div>
              )}
            </div>

            <div style={{ display: "flex", gap: 10 }}>
              <label style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                <span className="text-muted" style={{ fontSize: 12 }}>
                  {t("import.crop.columns")}
                </span>
                <input
                  className="input"
                  inputMode="numeric"
                  value={columns}
                  onChange={(event) => {
                    manualEditRef.current = true;
                    setColumns(event.target.value.replace(/[^0-9]/g, ""));
                  }}
                  style={{ minHeight: 46 }}
                />
              </label>
              <label style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                <span className="text-muted" style={{ fontSize: 12 }}>
                  {t("import.crop.rows")}
                </span>
                <input
                  className="input"
                  inputMode="numeric"
                  value={rows}
                  onChange={(event) => {
                    manualEditRef.current = true;
                    setRows(event.target.value.replace(/[^0-9]/g, ""));
                  }}
                  style={{ minHeight: 46 }}
                />
              </label>
            </div>
          </div>
        )}

        {step === 3 && (
          <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            {/* StitchHaven (ADR 0024): a chart in several photos, joined. */}
            {job !== null && job.detection?.grid_type === "D" && (
              <ShPhotoParts
                jobId={job.id}
                pageCount={job.page_count}
                onJob={(updated) => {
                  setJob(updated);
                  applyConfig(updated.config);
                  setActiveIndex(1);
                }}
              />
            )}
            {/* StitchHaven (ADR 0023): the symbol gallery (merge and split groups). */}
            {job !== null && job.detection?.grid_type === "D" && (
              <ShPhotoGroups
                jobId={job.id}
                palette={palette}
                onJob={(updated) => {
                  setJob(updated);
                  applyConfig(updated.config);
                  setActiveIndex(1);
                }}
              />
            )}
            {/* StitchHaven (ADR 0022): the key of a photo chart, from other photos. */}
            {job !== null && job.detection?.grid_type === "D" && (
                <ShPhotoKeyImport
                  jobId={job.id}
                  missing={palette.filter((entry) => !entry.code).length}
                  onJob={(updated) => {
                    setJob(updated);
                    setPalette(updated.config.palette);
                  }}
                />
              )}
            {/* StitchHaven (ADR 0018): Pattern Keeper progress and thread swaps. */}
            {job !== null && (
              <ShPatternKeeperImport
                jobId={job.id}
                palette={palette}
                onJob={(updated) => {
                  setJob(updated);
                  setPalette(updated.config.palette);
                }}
                onPalette={(next) => {
                  setPalette(next);
                  void saveConfig(job.id, { palette: paletteForApi(next) });
                }}
              />
            )}
            <div className="text-muted" style={{ fontSize: 13 }}>
              {t("import.paint.hint")}
            </div>

            <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
              {palette.map((entry, index) => (
                <button
                  key={index}
                  type="button"
                  className="badge"
                  aria-pressed={activeIndex === index + 1}
                  onClick={() => setActiveIndex(index + 1)}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 6,
                    border:
                      activeIndex === index + 1
                        ? "2px solid var(--color-accent)"
                        : "2px solid transparent",
                  }}
                >
                  <span
                    className="swatch"
                    style={{ width: 18, height: 18, background: entry.rgb_hex }}
                  />
                  {entry.symbol_svg !== null && entry.symbol_svg !== undefined && (
                    // Real symbol cut out of the PDF (Lot 4) — see
                    // `ColorList.tsx` for the same principle in Tracking.
                    <img
                      src={`data:image/svg+xml;base64,${btoa(entry.symbol_svg)}`}
                      alt=""
                      style={{ width: 16, height: 16 }}
                    />
                  )}
                  {/* StitchHaven (ADR 0021): a blend shows both threads. */}
                  {entry.blend_code ? `${entry.code} + ${entry.blend_code}` : entry.code || entry.name || "—"}
                </button>
              ))}
              <button
                type="button"
                className="badge"
                aria-pressed={activeIndex === 0}
                onClick={() => setActiveIndex(0)}
              >
                🧹 {t("import.paint.eraser")}
              </button>
              <button type="button" className="btn btn-ghost" style={{ minHeight: 32 }} onClick={addPaletteEntry}>
                + {t("import.palette.add")}
              </button>
            </div>

            <StitchTypeBar stitch={stitch} onChange={setStitch} />

            {/* The generated grid, and the imported file next to it to check
                it against (issue #40): side by side when there is room, on
                demand below the grid on a phone. */}
            <div
              style={{
                display: "grid",
                gridTemplateColumns: wide && job !== null ? "minmax(0, 1fr) minmax(0, 1fr)" : "minmax(0, 1fr)",
                gap: 16,
                alignItems: "start",
              }}
            >
              {palette.length === 0 ? (
                <p className="text-muted" style={{ fontSize: 13 }}>
                  {t("import.palette.empty")}
                </p>
              ) : (
                <ImportGridPainter
                  painter={painter}
                  activeIndex={activeIndex}
                  stitch={stitch}
                  uncertainCells={uncertainCellsSet}
                />
              )}
              {job !== null && !wide && (
                <button
                  type="button"
                  className="btn btn-secondary"
                  style={{ minHeight: 44, justifySelf: "start", padding: "0 16px" }}
                  aria-expanded={showSource}
                  onClick={() => setShowSource((shown) => !shown)}
                >
                  {t(showSource ? "import.source.hide" : "import.source.show")}
                </button>
              )}
              {job !== null && (wide || showSource) && (
                <SourcePreview jobId={job.id} pageCount={job.page_count} initialPage={page} />
              )}
            </div>

            {/* DMC is the only thread chart (issue #38): said once, read-only,
                so nobody wonders which brand the codes below belong to. */}
            <p className="text-muted" style={{ fontSize: 13, margin: 0 }}>
              {t("import.palette.chart")}
            </p>

            <div
              style={{
                display: "grid",
                gridTemplateColumns: wide ? "repeat(2, 1fr)" : "1fr",
                gap: 8,
              }}
            >
              {palette.map((entry, index) => {
                const hasRealSymbol = entry.symbol_svg !== null && entry.symbol_svg !== undefined;
                return (
                  <div
                    key={index}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 8,
                      padding: "8px 10px",
                      borderRadius: 14,
                      background:
                        activeIndex === index + 1 ? "var(--color-surface)" : "transparent",
                    }}
                  >
                    <input
                      type="color"
                      value={entry.rgb_hex}
                      onChange={(event) => updatePaletteEntry(index, { rgb_hex: event.target.value })}
                      onBlur={commitPaletteEdits}
                      style={{ width: 34, height: 34, flex: "none", border: 0, background: "none" }}
                      aria-label={t("import.legend.color")}
                    />
                    {hasRealSymbol ? (
                      // Real symbol cut out of the PDF (Lot 4): shown as is,
                      // its internal key (`symbol_key`) is never meant to be
                      // displayed. A tap replaces it with a symbol of one's
                      // own choosing (issue #42).
                      <button
                        type="button"
                        className="btn btn-secondary btn-icon"
                        style={{ flex: "none" }}
                        aria-label={t("import.legend.replaceSymbol")}
                        title={t("import.legend.replaceSymbol")}
                        onClick={() => replacePdfSymbol(index)}
                      >
                        <img
                          src={`data:image/svg+xml;base64,${btoa(entry.symbol_svg as string)}`}
                          alt=""
                          style={{ width: 28, height: 28 }}
                        />
                      </button>
                    ) : (
                      <>
                        <input
                          className="input"
                          style={{ width: 44, textAlign: "center", flex: "none" }}
                          maxLength={2}
                          placeholder={t("import.legend.symbol")}
                          aria-label={t("import.legend.symbol")}
                          value={entry.symbol_key}
                          autoFocus={focusSymbolIndex === index}
                          onFocus={(event) => event.target.select()}
                          onChange={(event) =>
                            updatePaletteEntry(index, { symbol_key: event.target.value })
                          }
                          onBlur={() => {
                            setFocusSymbolIndex(null);
                            commitPaletteEdits();
                          }}
                        />
                        {entry.pdf_symbol_svg !== undefined && (
                          <button
                            type="button"
                            className="btn btn-icon btn-ghost"
                            style={{ flex: "none" }}
                            aria-label={t("import.legend.restoreSymbol")}
                            title={t("import.legend.restoreSymbol")}
                            onClick={() => restorePdfSymbol(index)}
                          >
                            ↺
                          </button>
                        )}
                      </>
                    )}
                    <input
                      className="input"
                      style={{ width: 90 }}
                      placeholder={t("import.legend.code")}
                      value={entry.code}
                      onChange={(event) => updatePaletteEntry(index, { code: event.target.value })}
                      onBlur={commitPaletteEdits}
                    />
                    <input
                      className="input"
                      style={{ flex: 1, minWidth: 0 }}
                      placeholder={t("import.legend.name")}
                      value={entry.name}
                      onChange={(event) => updatePaletteEntry(index, { name: event.target.value })}
                      onBlur={commitPaletteEdits}
                    />
                    <button
                      type="button"
                      className="btn btn-icon btn-ghost"
                      aria-label={t("import.palette.remove")}
                      onClick={() => removePaletteEntry(index)}
                    >
                      ✕
                    </button>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {step === 4 && (
          <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            {previewPattern === null ? (
              <p className="tag tag-accent" style={{ margin: 0 }}>
                {t("import.recap.incomplete")}
              </p>
            ) : (
              <>
                <div
                  style={{
                    borderRadius: 22,
                    overflow: "hidden",
                    background: "var(--color-neutral-200)",
                    aspectRatio: "1.4",
                  }}
                >
                  <PatternThumbnail pattern={previewPattern} progress={null} label={name} />
                </div>
                <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                  <span className="text-muted" style={{ fontSize: 12 }}>
                    {t("import.recap.name")}
                  </span>
                  <input
                    className="input"
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    style={{ minHeight: 46 }}
                  />
                </label>
                <label style={{ display: "flex", flexDirection: "column", gap: 4, maxWidth: 160 }}>
                  <span className="text-muted" style={{ fontSize: 12 }}>
                    {t("import.recap.fabric")}
                  </span>
                  <input
                    className="input"
                    inputMode="numeric"
                    value={fabricCount}
                    onChange={(event) => {
                      manualFabricEditRef.current = true;
                      setFabricCount(event.target.value.replace(/[^0-9]/g, ""));
                    }}
                    style={{ minHeight: 46 }}
                  />
                </label>
                <div
                  style={{
                    display: "grid",
                    gridTemplateColumns: "repeat(auto-fit, minmax(120px, 1fr))",
                    gap: 10,
                  }}
                >
                  {[
                    {
                      label: t("import.recap.size"),
                      value: `${previewPattern.width} × ${previewPattern.height}`,
                    },
                    { label: t("import.recap.stitches"), value: String(preview?.filled_count ?? 0) },
                    { label: t("import.recap.colors"), value: String(previewPattern.palette.length) },
                  ].map((tile) => (
                    <div
                      key={tile.label}
                      style={{ padding: "14px 16px", borderRadius: 20, background: "var(--color-surface)" }}
                    >
                      <div
                        className="text-muted"
                        style={{ fontSize: 11, textTransform: "uppercase", letterSpacing: "0.08em" }}
                      >
                        {tile.label}
                      </div>
                      <div style={{ fontFamily: "var(--font-heading)", fontSize: 20 }}>{tile.value}</div>
                    </div>
                  ))}
                </div>
                <label
                  style={{
                    display: "flex",
                    alignItems: "flex-start",
                    gap: 10,
                    padding: "14px 16px",
                    borderRadius: 20,
                    background: "var(--color-surface)",
                    cursor: "pointer",
                  }}
                >
                  <input
                    type="checkbox"
                    checked={saveAsRecipe}
                    onChange={(event) => setSaveAsRecipe(event.target.checked)}
                    style={{ marginTop: 3, minWidth: 18, minHeight: 18 }}
                  />
                  <span style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                    <span style={{ fontSize: 13, fontWeight: 600 }}>
                      {t("import.recap.saveRecipe")}
                    </span>
                    <span className="text-muted" style={{ fontSize: 12 }}>
                      {t("import.recap.saveRecipe.hint")}
                    </span>
                  </span>
                </label>
                {saveAsRecipe && (
                  <label style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                    <span className="text-muted" style={{ fontSize: 12 }}>
                      {t("import.recap.saveRecipe.label")}
                    </span>
                    <input
                      className="input"
                      value={recipeLabel}
                      onChange={(event) => setRecipeLabel(event.target.value)}
                      style={{ minHeight: 46 }}
                    />
                  </label>
                )}
                {recipeError !== null && (
                  <p className="tag tag-accent" style={{ margin: 0 }}>
                    {t("import.recap.saveRecipe.error", { message: recipeError })}
                  </p>
                )}
                {commitError !== null && (
                  <p className="tag tag-accent" style={{ margin: 0 }}>
                    {t("import.finish.error", { message: commitError })}
                  </p>
                )}
              </>
            )}
          </div>
        )}

        {step > 1 && (
          <div style={{ display: "flex", gap: 10, marginTop: 16 }}>
            <button
              type="button"
              className="btn btn-secondary"
              style={{ flex: 1, minHeight: 52 }}
              onClick={() => setStep((current) => Math.max(1, current - 1))}
            >
              {t("import.back")}
            </button>
            <button
              type="button"
              className="btn btn-primary"
              style={{ flex: 2, minHeight: 52 }}
              disabled={
                (step === 2 && !dimensionsValid) ||
                (step === 3 && palette.length === 0) ||
                (step === 4 &&
                  (previewPattern === null ||
                    name.trim() === "" ||
                    committing ||
                    (saveAsRecipe && recipeLabel.trim() === "")))
              }
              onClick={() => {
                if (step === 2) void goToPalette();
                else if (step === 3) void goToRecap();
                else if (step === STEP_COUNT) void finish();
                else setStep((current) => current + 1);
              }}
            >
              {step === STEP_COUNT ? t("import.finish") : t("import.continue")}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
