/**
 * StitchHaven (phase 0.2, addendum §1 rule 6): the (?) button on every screen,
 * the 3-card first-open walkthrough, and the "How it works" page.
 */

import { useEffect, useState } from "react";

import { useT } from "../i18n";
import type { TranslationKey } from "../i18n/fr";

export type HelpTopic = "home" | "track" | "create" | "threads" | "stats" | "settings" | "import";

const WALKTHROUGH_KEY = "sh.walkthroughDone";

const HELP_TEXT: Record<HelpTopic, { title: TranslationKey; lines: TranslationKey[] }> = {
  home: { title: "sh.help.home.title", lines: ["sh.help.home.1", "sh.help.home.2", "sh.help.home.3"] },
  track: { title: "sh.help.track.title", lines: ["sh.help.track.1", "sh.help.track.2", "sh.help.track.3", "sh.help.track.4"] },
  create: { title: "sh.help.create.title", lines: ["sh.help.create.1", "sh.help.create.2"] },
  threads: { title: "sh.help.threads.title", lines: ["sh.help.threads.1", "sh.help.threads.2"] },
  stats: { title: "sh.help.stats.title", lines: ["sh.help.stats.1", "sh.help.stats.2"] },
  settings: { title: "sh.help.settings.title", lines: ["sh.help.settings.1", "sh.help.settings.2"] },
  import: { title: "sh.help.import.title", lines: ["sh.help.import.1", "sh.help.import.2"] },
};

function Sheet({
  label,
  onClose,
  children,
}: {
  label: string;
  onClose: () => void;
  children: React.ReactNode;
}) {
  const t = useT();
  useEffect(() => {
    const onKey = (event: KeyboardEvent): void => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="sh-overlay" role="presentation" onClick={onClose}>
      <div
        className="sh-sheet"
        role="dialog"
        aria-modal="true"
        aria-label={label}
        onClick={(event) => event.stopPropagation()}
      >
        {children}
        <button type="button" className="btn btn-secondary" style={{ minHeight: 48 }} onClick={onClose}>
          {t("sh.help.close")}
        </button>
      </div>
    </div>
  );
}

/** The round (?) button; opens the help for `topic`. */
export function HelpButton({
  topic,
  onHowItWorks,
}: {
  topic: HelpTopic;
  onHowItWorks?: () => void;
}) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const help = HELP_TEXT[topic];
  return (
    <>
      <button
        type="button"
        className="sh-icon-btn"
        aria-label={t("sh.help.button")}
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
        style={{ fontSize: 17, fontWeight: 600 }}
      >
        ?
      </button>
      {open && (
        <Sheet label={t(help.title)} onClose={() => setOpen(false)}>
          <h2>{t(help.title)}</h2>
          <ul style={{ margin: 0, paddingLeft: 20, display: "grid", gap: 8 }}>
            {help.lines.map((line) => (
              <li key={line}>{t(line)}</li>
            ))}
          </ul>
          {onHowItWorks !== undefined && (
            <button
              type="button"
              className="btn btn-primary"
              style={{ minHeight: 48 }}
              onClick={() => {
                setOpen(false);
                onHowItWorks();
              }}
            >
              {t("sh.howto.title")}
            </button>
          )}
        </Sheet>
      )}
    </>
  );
}

const CARDS: Array<{ title: TranslationKey; body: TranslationKey }> = [
  { title: "sh.walk.1.title", body: "sh.walk.1.body" },
  { title: "sh.walk.2.title", body: "sh.walk.2.body" },
  { title: "sh.walk.3.title", body: "sh.walk.3.body" },
];

function walkthroughSeen(): boolean {
  try {
    return localStorage.getItem(WALKTHROUGH_KEY) === "1";
  } catch {
    return true;
  }
}

/** Three cards, shown once per device the first time the app opens. */
export function Walkthrough() {
  const t = useT();
  const [step, setStep] = useState<number | null>(() => (walkthroughSeen() ? null : 0));
  if (step === null) return null;
  const finish = (): void => {
    try {
      localStorage.setItem(WALKTHROUGH_KEY, "1");
    } catch {
      // Private mode: it will show again next time, which is harmless.
    }
    setStep(null);
  };
  const card = CARDS[step]!;
  const last = step === CARDS.length - 1;
  return (
    <div className="sh-overlay" role="presentation">
      <div className="sh-sheet" role="dialog" aria-modal="true" aria-label={t("sh.walk.label")}>
        <h2>{t(card.title)}</h2>
        <p>{t(card.body)}</p>
        <div className="sh-dots" aria-hidden="true">
          {CARDS.map((c, index) => (
            <span key={c.title} data-on={index === step} />
          ))}
        </div>
        <div style={{ display: "flex", gap: 10 }}>
          <button type="button" className="btn btn-secondary" style={{ minHeight: 48, flex: 1 }} onClick={finish}>
            {t("sh.walk.skip")}
          </button>
          <button
            type="button"
            className="btn btn-primary"
            style={{ minHeight: 48, flex: 1 }}
            onClick={() => (last ? finish() : setStep(step + 1))}
          >
            {t(last ? "sh.walk.start" : "sh.walk.next")}
          </button>
        </div>
      </div>
    </div>
  );
}

/** "How it works": the whole app on one page, in plain words. */
export function HowItWorksScreen({ onBack }: { onBack: () => void }) {
  const t = useT();
  const sections: Array<{ title: TranslationKey; body: TranslationKey }> = [
    { title: "sh.howto.add.title", body: "sh.howto.add.body" },
    { title: "sh.howto.mark.title", body: "sh.howto.mark.body" },
    { title: "sh.howto.move.title", body: "sh.howto.move.body" },
    { title: "sh.howto.highlight.title", body: "sh.howto.highlight.body" },
    { title: "sh.howto.lock.title", body: "sh.howto.lock.body" },
    { title: "sh.howto.sync.title", body: "sh.howto.sync.body" },
    { title: "sh.howto.themes.title", body: "sh.howto.themes.body" },
  ];
  return (
    <div className="screen" style={{ maxWidth: 680 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 16 }}>
        <button type="button" className="sh-icon-btn" onClick={onBack} aria-label={t("track.back")}>
          ‹
        </button>
        <h2 style={{ margin: 0 }}>{t("sh.howto.title")}</h2>
      </div>
      <div style={{ display: "grid", gap: 14 }}>
        {sections.map((section) => (
          <section key={section.title} className="card" style={{ padding: 16 }}>
            <h3 style={{ margin: "0 0 6px", fontSize: 16 }}>{t(section.title)}</h3>
            <p className="text-muted" style={{ margin: 0, fontSize: 15, lineHeight: 1.5 }}>
              {t(section.body)}
            </p>
          </section>
        ))}
      </div>
    </div>
  );
}
