// StitchHaven (phase 0.7, ADR 0012): Settings panel for chart symbols: the printable
// test sheet and "forget my symbols".
import { useEffect, useState } from "react";

import { useT } from "../i18n";
import { fetchRememberedSymbols, forgetRememberedSymbols, symbolTestSheetUrl } from "../lib/shExports";

export function ShSymbolsPanel() {
  const t = useT();
  const [count, setCount] = useState<number | null>(null);
  const [done, setDone] = useState(false);
  useEffect(() => {
    void fetchRememberedSymbols()
      .then((list) => setCount(list.length))
      .catch(() => setCount(null));
  }, []);
  return (
    <section className="panel">
      <div>
        <div className="panel-title">{t("sh.symbols.title")}</div>
        <div className="text-muted" style={{ fontSize: 12 }}>
          {t("sh.symbols.hint")}
        </div>
      </div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
        <a className="btn btn-secondary" style={{ minHeight: 40, padding: "0 14px" }} href={symbolTestSheetUrl("letter")} download>
          {t("sh.symbols.sheet")} ({t("sh.downloads.letter")})
        </a>
        <a className="btn btn-secondary" style={{ minHeight: 40, padding: "0 14px" }} href={symbolTestSheetUrl("a4")} download>
          {t("sh.symbols.sheet")} ({t("sh.downloads.a4")})
        </a>
      </div>
      {count !== null && count > 0 && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
          <span className="text-muted" style={{ fontSize: 13 }}>
            {t("sh.symbols.remembered", { count })}
          </span>
          <button
            type="button"
            className="btn btn-secondary"
            style={{ minHeight: 40, padding: "0 14px" }}
            onClick={() =>
              void forgetRememberedSymbols().then(() => {
                setCount(0);
                setDone(true);
              })
            }
          >
            {t("sh.symbols.forget")}
          </button>
        </div>
      )}
      {done && (
        <p role="status" className="text-muted" style={{ margin: 0, fontSize: 13 }}>
          {t("sh.symbols.forgotten")}
        </p>
      )}
    </section>
  );
}
