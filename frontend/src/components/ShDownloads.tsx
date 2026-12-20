// StitchHaven (phase 0.7, ADR 0012): chart downloads (PDF for Pattern Keeper or for
// printing, PNG picture, CSV thread list).
import { useState } from "react";

import { useT } from "../i18n";
import { csvExportUrl, pdfExportUrl, pngExportUrl, type Paper } from "../lib/shExports";

function defaultPaper(): Paper {
  // Letter in the US and Canada, A4 almost everywhere else.
  const region = (navigator.language.split("-")[1] ?? "").toUpperCase();
  return ["US", "CA", "MX", "PH"].includes(region) ? "letter" : "a4";
}

export function ShDownloads({ patternId }: { patternId: string }) {
  const t = useT();
  const [paper, setPaper] = useState<Paper>(defaultPaper);
  return (
    <section className="sh-downloads" aria-labelledby="sh-downloads-title">
      <h3 id="sh-downloads-title">{t("sh.downloads.title")}</h3>
      <div className="sh-downloads-row">
        <span className="text-muted" style={{ fontSize: 13 }}>
          {t("sh.downloads.paper")}
        </span>
        <div className="seg" role="group" aria-label={t("sh.downloads.paper")}>
          <button type="button" aria-pressed={paper === "letter"} onClick={() => setPaper("letter")}>
            {t("sh.downloads.letter")}
          </button>
          <button type="button" aria-pressed={paper === "a4"} onClick={() => setPaper("a4")}>
            {t("sh.downloads.a4")}
          </button>
        </div>
      </div>
      <div className="sh-downloads-row">
        <a className="btn btn-secondary" href={pdfExportUrl(patternId, "pattern_keeper", paper)} download>
          {t("sh.downloads.patternKeeper")}
        </a>
        <a className="btn btn-secondary" href={pdfExportUrl(patternId, "print", paper)} download>
          {t("sh.downloads.print")}
        </a>
        <a className="btn btn-secondary" href={pngExportUrl(patternId)} download>
          {t("sh.downloads.png")}
        </a>
        <a className="btn btn-secondary" href={csvExportUrl(patternId)} download>
          {t("sh.downloads.csv")}
        </a>
      </div>
      <p className="text-muted" style={{ margin: 0, fontSize: 12 }}>
        {t("sh.downloads.note")}
      </p>
    </section>
  );
}
