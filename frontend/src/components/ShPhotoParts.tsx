// StitchHaven (ADR 0024): a photo chart from several photos. The user adds photos of
// the chart's other parts (or joins the pages of a scanned PDF); they're joined where
// they overlap, shown on a small map with the seams, and any photo can be moved by a
// square (or placed by row and column, for pages that don't overlap).
import { useEffect, useState } from "react";

import { useT } from "../i18n";
import {
  apiFetch,
  errorFrom,
  fetchImport,
  translateApiError,
  type ApiImportJob,
} from "../lib/api";

interface Part {
  number: number;
  row: number;
  col: number;
  rows: number;
  columns: number;
  joined: boolean;
  thumbnail: string;
}

interface Layout {
  rows: number;
  columns: number;
  parts: Part[];
  skipped: number[];
}

const base = (jobId: string): string =>
  `/api/imports/${encodeURIComponent(jobId)}/parts`;

async function load(jobId: string): Promise<Layout | null> {
  const response = await apiFetch(base(jobId));
  if (response.status === 404) return null;
  if (!response.ok) throw await errorFrom(response);
  return (await response.json()) as Layout;
}

async function join(jobId: string, photos: File[]): Promise<Layout> {
  const body = new FormData();
  for (const photo of photos) body.append("photos", photo);
  const response = await apiFetch(base(jobId), { method: "POST", body });
  if (!response.ok) throw await errorFrom(response);
  return (await response.json()) as Layout;
}

async function move(
  jobId: string,
  number: number,
  row: number,
  col: number,
): Promise<Layout> {
  const response = await apiFetch(`${base(jobId)}/${number}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ row, col }),
  });
  if (!response.ok) throw await errorFrom(response);
  return (await response.json()) as Layout;
}

function PartsMap({
  layout,
  selected,
  onSelect,
}: {
  layout: Layout;
  selected: number;
  onSelect: (number: number) => void;
}) {
  const t = useT();
  return (
    <svg
      className="sh-parts-map"
      viewBox={`-1 -1 ${layout.columns + 2} ${layout.rows + 2}`}
      role="img"
      aria-label={t("sh.photoParts.mapAlt", {
        photos: layout.parts.length,
        columns: layout.columns,
        rows: layout.rows,
      })}
    >
      <rect
        x={0}
        y={0}
        width={layout.columns}
        height={layout.rows}
        className="sh-parts-map-chart"
      />
      {layout.parts.map((part) => (
        <g
          key={part.number}
          onClick={() => onSelect(part.number)}
          style={{ cursor: "pointer" }}
        >
          <image
            href={part.thumbnail}
            x={part.col}
            y={part.row}
            width={part.columns}
            height={part.rows}
            preserveAspectRatio="none"
            opacity={part.number === selected ? 0.9 : 0.55}
          />
          <rect
            x={part.col}
            y={part.row}
            width={part.columns}
            height={part.rows}
            className={
              "sh-parts-map-photo" +
              (part.joined ? "" : " sh-parts-map-apart") +
              (part.number === selected ? " sh-parts-map-selected" : "")
            }
          />
          <text
            x={part.col + part.columns / 2}
            y={part.row + part.rows / 2}
            className="sh-parts-map-label"
            fontSize={Math.max(3, Math.min(layout.rows, layout.columns) / 8)}
          >
            {part.number}
          </text>
        </g>
      ))}
    </svg>
  );
}

export function ShPhotoParts({
  jobId,
  pageCount,
  onJob,
}: {
  jobId: string;
  /** Pages of the uploaded file: a scanned PDF of several pages can be joined as is. */
  pageCount: number;
  onJob: (job: ApiImportJob) => void;
}) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [photos, setPhotos] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [layout, setLayout] = useState<Layout | null>(null);
  const [selected, setSelected] = useState(1);
  const [row, setRow] = useState("");
  const [col, setCol] = useState("");

  useEffect(() => {
    let live = true;
    load(jobId)
      .then((found) => {
        if (live && found !== null) {
          setLayout(found);
          setOpen(true);
        }
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [jobId]);

  const part = layout?.parts.find((p) => p.number === selected) ?? null;
  useEffect(() => {
    if (part !== null) {
      setRow(String(part.row + 1));
      setCol(String(part.col + 1));
    }
  }, [part?.number, part?.row, part?.col]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (work: () => Promise<Layout>): Promise<void> => {
    setBusy(true);
    setError(null);
    try {
      setLayout(await work());
      onJob(await fetchImport(jobId));
    } catch (caught) {
      setError(translateApiError(t, caught));
    } finally {
      setBusy(false);
    }
  };

  const nudge = (dr: number, dc: number): void => {
    if (part === null) return;
    void run(() => move(jobId, part.number, part.row + dr, part.col + dc));
  };
  const placeAt = (): void => {
    const r = Number.parseInt(row, 10);
    const c = Number.parseInt(col, 10);
    if (part === null || Number.isNaN(r) || Number.isNaN(c)) return;
    void run(() => move(jobId, part.number, r - 1, c - 1));
  };

  const apart = layout?.parts.filter((p) => !p.joined).length ?? 0;
  const canJoin = photos.length > 0 || pageCount > 1;

  return (
    <section
      className="card sh-pk-import"
      aria-labelledby="sh-photo-parts-title"
    >
      <button
        type="button"
        className="sh-pk-import-toggle"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <strong id="sh-photo-parts-title">{t("sh.photoParts.title")}</strong>
        <span className="text-muted">
          {layout === null
            ? t("sh.photoParts.hint")
            : t("sh.photoParts.joinedHint", { photos: layout.parts.length })}
        </span>
      </button>
      {open && (
        <div className="sh-pk-import-body">
          <label
            className="btn btn-secondary"
            style={{ alignSelf: "flex-start" }}
          >
            {photos.length === 0
              ? t("sh.photoParts.choose")
              : t("sh.photoParts.chosen", { count: photos.length })}
            <input
              type="file"
              accept="image/png,image/jpeg"
              multiple
              hidden
              onChange={(event) =>
                setPhotos(Array.from(event.target.files ?? []))
              }
            />
          </label>
          <button
            type="button"
            className="btn btn-primary"
            style={{ alignSelf: "flex-start" }}
            disabled={busy || !canJoin}
            onClick={() => void run(() => join(jobId, photos))}
          >
            {busy
              ? t("sh.photoGroups.working")
              : photos.length === 0 && pageCount > 1
                ? t("sh.photoParts.joinPages", { pages: pageCount })
                : t("sh.photoParts.join")}
          </button>
          {error !== null && (
            <p className="sh-editor-error" role="alert">
              {error}
            </p>
          )}
          {layout !== null && (
            <>
              <p role="status" style={{ margin: 0 }}>
                {apart > 0
                  ? t("sh.photoParts.apart", { count: apart })
                  : t("sh.photoParts.allJoined", {
                      photos: layout.parts.length,
                      columns: layout.columns,
                      rows: layout.rows,
                    })}
              </p>
              {layout.skipped.length > 0 && (
                <p className="text-muted" style={{ margin: 0 }}>
                  {t("sh.photoParts.skipped", {
                    photos: layout.skipped.join(", "),
                  })}
                </p>
              )}
              <PartsMap
                layout={layout}
                selected={selected}
                onSelect={setSelected}
              />
              <div className="sh-parts-controls">
                <label>
                  {t("sh.photoParts.photo")}{" "}
                  <select
                    aria-label={t("sh.photoParts.photo")}
                    value={selected}
                    onChange={(event) =>
                      setSelected(Number(event.target.value))
                    }
                  >
                    {layout.parts.map((p) => (
                      <option key={p.number} value={p.number}>
                        {t("sh.photoParts.photoNumber", { number: p.number })}
                      </option>
                    ))}
                  </select>
                </label>
                <div
                  className="sh-parts-arrows"
                  role="group"
                  aria-label={t("sh.photoParts.moveGroup")}
                >
                  <button
                    type="button"
                    className="btn btn-secondary"
                    disabled={busy}
                    onClick={() => nudge(0, -1)}
                    aria-label={t("sh.photoParts.left")}
                  >
                    ←
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    disabled={busy}
                    onClick={() => nudge(-1, 0)}
                    aria-label={t("sh.photoParts.up")}
                  >
                    ↑
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    disabled={busy}
                    onClick={() => nudge(1, 0)}
                    aria-label={t("sh.photoParts.down")}
                  >
                    ↓
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    disabled={busy}
                    onClick={() => nudge(0, 1)}
                    aria-label={t("sh.photoParts.right")}
                  >
                    →
                  </button>
                </div>
                <label>
                  {t("sh.photoParts.row")}{" "}
                  <input
                    type="number"
                    value={row}
                    onChange={(event) => setRow(event.target.value)}
                    style={{ width: 70 }}
                  />
                </label>
                <label>
                  {t("sh.photoParts.column")}{" "}
                  <input
                    type="number"
                    value={col}
                    onChange={(event) => setCol(event.target.value)}
                    style={{ width: 70 }}
                  />
                </label>
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={busy}
                  onClick={placeAt}
                >
                  {t("sh.photoParts.place")}
                </button>
              </div>
              <p className="text-muted" style={{ margin: 0 }}>
                {t("sh.photoParts.placeHint")}
              </p>
            </>
          )}
        </div>
      )}
    </section>
  );
}
