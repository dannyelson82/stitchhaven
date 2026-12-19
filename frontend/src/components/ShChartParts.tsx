// StitchHaven (phase 0.3): build one chart from several files, or add a
// stitch-along part later. Each file is imported on its own first (it shows
// up in the library), then added here at a position; see
// backend/app/chart_parts.py for what is kept.
import { useEffect, useState } from "react";

import { useT } from "../i18n";
import {
  addChartPart,
  fetchChartSources,
  fetchPatterns,
  translateApiError,
  type ApiAddPartResult,
  type ApiChartSource,
  type ApiPatternSummary,
} from "../lib/api";
import type { Pattern } from "../pattern/types";

type Placement = "right" | "below" | "custom";

interface Props {
  pattern: Pattern;
  onChanged: () => void;
}

export function ShChartParts({ pattern, onChanged }: Props) {
  const t = useT();
  const [sources, setSources] = useState<ApiChartSource[]>([]);
  const [others, setOthers] = useState<ApiPatternSummary[]>([]);
  const [open, setOpen] = useState(false);
  const [partId, setPartId] = useState("");
  const [placement, setPlacement] = useState<Placement>("right");
  const [column, setColumn] = useState(1);
  const [row, setRow] = useState(1);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ApiAddPartResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    fetchChartSources(pattern.id)
      .then((rows) => live && setSources(rows))
      .catch(() => live && setSources([]));
    return () => {
      live = false;
    };
  }, [pattern.id, pattern.width, pattern.height]);

  useEffect(() => {
    if (!open) return;
    let live = true;
    fetchPatterns()
      .then((rows) => {
        if (!live) return;
        const list = rows.filter((row) => row.id !== pattern.id);
        setOthers(list);
        setPartId((current) => current || (list[0]?.id ?? ""));
      })
      .catch(() => live && setOthers([]));
    return () => {
      live = false;
    };
  }, [open, pattern.id]);

  const submit = async (): Promise<void> => {
    const x =
      placement === "right"
        ? pattern.width
        : placement === "below"
          ? 0
          : column - 1;
    const y =
      placement === "below"
        ? pattern.height
        : placement === "right"
          ? 0
          : row - 1;
    setBusy(true);
    setError(null);
    try {
      setResult(await addChartPart(pattern.id, partId, x, y));
      setOpen(false);
      setPartId("");
      onChanged();
    } catch (failure) {
      setError(translateApiError(t, failure));
    } finally {
      setBusy(false);
    }
  };

  const field = {
    display: "flex",
    flexDirection: "column",
    gap: 4,
    fontSize: 13,
  } as const;

  return (
    <div
      style={{
        padding: 20,
        borderRadius: 26,
        background: "var(--color-surface)",
        marginBottom: 16,
      }}
    >
      <div
        style={{
          fontFamily: "var(--font-heading)",
          fontSize: 18,
          marginBottom: 6,
        }}
      >
        {t("sh.parts.title")}
      </div>
      <p className="text-muted" style={{ fontSize: 13, margin: "0 0 10px" }}>
        {t("sh.parts.hint")}
      </p>
      {sources.length > 0 && (
        <ol style={{ margin: "0 0 12px", paddingLeft: 20, fontSize: 13 }}>
          {sources.map((source) => (
            <li key={source.part_number}>
              {t("sh.parts.source", {
                name: source.filename,
                column: source.x + 1,
                row: source.y + 1,
                width: source.width,
                height: source.height,
              })}
            </li>
          ))}
        </ol>
      )}
      {result !== null && (
        <p className="tag" style={{ margin: "0 0 10px" }}>
          {t("sh.parts.added", {
            number: result.part_number,
            cells: result.added_cells,
            width: result.width,
            height: result.height,
          })}
          {result.conflicts > 0 &&
            " " + t("sh.parts.conflicts", { count: result.conflicts })}
        </p>
      )}
      {!open ? (
        <button
          type="button"
          className="btn btn-secondary"
          style={{ minHeight: 40 }}
          onClick={() => {
            setOpen(true);
            setResult(null);
          }}
        >
          {t("sh.parts.add")}
        </button>
      ) : (
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            gap: 10,
            maxWidth: 420,
          }}
        >
          {others.length === 0 ? (
            <p className="text-muted" style={{ fontSize: 13, margin: 0 }}>
              {t("sh.parts.none")}
            </p>
          ) : (
            <>
              <label style={field}>
                {t("sh.parts.which")}
                <select
                  value={partId}
                  onChange={(event) => setPartId(event.target.value)}
                >
                  {others.map((other) => (
                    <option key={other.id} value={other.id}>
                      {other.name} ({other.width} × {other.height})
                    </option>
                  ))}
                </select>
              </label>
              <label style={field}>
                {t("sh.parts.where")}
                <select
                  value={placement}
                  onChange={(event) =>
                    setPlacement(event.target.value as Placement)
                  }
                >
                  <option value="right">{t("sh.parts.right")}</option>
                  <option value="below">{t("sh.parts.below")}</option>
                  <option value="custom">{t("sh.parts.custom")}</option>
                </select>
              </label>
              {placement === "custom" && (
                <div style={{ display: "flex", gap: 10 }}>
                  <label style={field}>
                    {t("sh.parts.column")}
                    <input
                      type="number"
                      min={1}
                      max={1000}
                      value={column}
                      onChange={(event) =>
                        setColumn(Math.max(1, Number(event.target.value)))
                      }
                    />
                  </label>
                  <label style={field}>
                    {t("sh.parts.row")}
                    <input
                      type="number"
                      min={1}
                      max={1000}
                      value={row}
                      onChange={(event) =>
                        setRow(Math.max(1, Number(event.target.value)))
                      }
                    />
                  </label>
                </div>
              )}
              <p className="text-muted" style={{ fontSize: 12, margin: 0 }}>
                {t("sh.parts.note")}
              </p>
            </>
          )}
          {error !== null && (
            <p className="tag tag-accent" style={{ margin: 0 }}>
              {error}
            </p>
          )}
          <div style={{ display: "flex", gap: 8 }}>
            <button
              type="button"
              className="btn btn-primary"
              style={{ minHeight: 40 }}
              disabled={busy || partId === ""}
              onClick={() => void submit()}
            >
              {t("sh.parts.confirm")}
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              style={{ minHeight: 40 }}
              onClick={() => setOpen(false)}
            >
              {t("sh.parts.cancel")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
