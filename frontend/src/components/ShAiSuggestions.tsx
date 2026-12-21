/**
 * StitchHaven (ADR 0026): AI suggestions, always labelled as AI and as suggestions.
 * Nothing here changes a chart.
 */

import { useT } from "../i18n";
import type { TranslationKey } from "../i18n/fr";
import type { AiReview } from "../lib/shAi";

const KIND: Record<string, TranslationKey> = {
  colour: "sh.ai.kind.colour",
  detail: "sh.ai.kind.detail",
  noise: "sh.ai.kind.noise",
  background: "sh.ai.kind.background",
  size: "sh.ai.kind.size",
  outline: "sh.ai.kind.outline",
  other: "sh.ai.kind.other",
};
const AREA: Record<string, TranslationKey> = {
  whole: "sh.ai.area.whole",
  top_left: "sh.ai.area.top_left",
  top: "sh.ai.area.top",
  top_right: "sh.ai.area.top_right",
  left: "sh.ai.area.left",
  centre: "sh.ai.area.centre",
  right: "sh.ai.area.right",
  bottom_left: "sh.ai.area.bottom_left",
  bottom: "sh.ai.area.bottom",
  bottom_right: "sh.ai.area.bottom_right",
};
const CELLS = [
  "top_left",
  "top",
  "top_right",
  "left",
  "centre",
  "right",
  "bottom_left",
  "bottom",
  "bottom_right",
];

/** A 3 × 3 picture of where the suggestion is about. */
function AreaMap({ area }: { area: string }) {
  return (
    <span className="sh-ai-area" aria-hidden="true">
      {CELLS.map((cell) => (
        <span key={cell} data-on={area === "whole" || area === cell} />
      ))}
    </span>
  );
}

export function ShAiSuggestions({ review }: { review: AiReview }) {
  const t = useT();
  return (
    <div className="sh-ai-suggestions" aria-label={t("sh.ai.suggestionsTitle")}>
      <div
        style={{
          display: "flex",
          gap: 8,
          alignItems: "center",
          flexWrap: "wrap",
        }}
      >
        <span className="tag tag-accent">{t("sh.ai.badge")}</span>
        <strong style={{ fontSize: 14 }}>{t("sh.ai.suggestionsTitle")}</strong>
      </div>
      <p className="text-muted" style={{ margin: 0, fontSize: 12 }}>
        {t("sh.ai.suggestionsFrom", {
          model: review.model,
          seconds: review.cached ? "0" : review.seconds.toFixed(1),
        })}
      </p>
      {review.suggestions.length === 0 ? (
        <p style={{ margin: 0, fontSize: 14 }}>{t("sh.ai.noSuggestions")}</p>
      ) : (
        <ul>
          {review.suggestions.map((s, i) => (
            <li key={i}>
              <AreaMap area={s.area} />
              <span>
                <strong>
                  {t(KIND[s.kind] ?? "sh.ai.kind.other")} ·{" "}
                  {t(AREA[s.area] ?? "sh.ai.area.whole")}
                </strong>
                <br />
                {s.text}
              </span>
            </li>
          ))}
        </ul>
      )}
      <p className="text-muted" style={{ margin: 0, fontSize: 12 }}>
        {t("sh.ai.onlySuggestions")}
      </p>
    </div>
  );
}
