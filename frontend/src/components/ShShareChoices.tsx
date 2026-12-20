/** StitchHaven: "Share with…" in a chart's menu (ADR 0011). The other person gets their
 * own copy with their own progress; nothing they do changes yours. */

import { useEffect, useState } from "react";

import { useT } from "../i18n";
import { translateApiError } from "../lib/api";
import { fetchPeople, shareChart } from "../lib/shPeople";

export function ShShareChoices({ patternId, onBack }: { patternId: string; onBack: () => void }) {
  const t = useT();
  const [people, setPeople] = useState<string[] | null>(null);
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchPeople()
      .then((rows) => setPeople(rows.map((row) => row.username)))
      .catch((err: unknown) => {
        setPeople([]);
        setError(translateApiError(t, err));
      });
  }, [t]);

  async function send(username: string) {
    setBusy(true);
    setError(null);
    try {
      await shareChart(patternId, username);
      setSentTo(username);
    } catch (err) {
      setError(translateApiError(t, err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="sh-confirm" data-testid="sh-share">
      <p style={{ margin: 0 }}>{t("sh.share.intro")}</p>
      {people !== null && people.length === 0 && error === null && (
        <p className="text-muted" style={{ margin: 0 }}>{t("sh.share.nobody")}</p>
      )}
      {people?.map((name) => (
        <button key={name} type="button" className="btn btn-secondary btn-block" style={{ minHeight: 48 }}
          disabled={busy || sentTo === name} onClick={() => void send(name)}>
          {sentTo === name ? t("sh.share.sent", { name }) : name}
        </button>
      ))}
      {error !== null && <p role="alert" className="tag tag-accent" style={{ margin: 0 }}>{error}</p>}
      <button type="button" className="btn btn-ghost btn-block" style={{ minHeight: 44 }} onClick={onBack}>
        {t("sh.share.back")}
      </button>
    </div>
  );
}
