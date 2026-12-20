import type { ReactNode } from "react";

import { useT } from "../i18n";
import type { Screen } from "../lib/router";
import { PlusIcon, SettingsIcon } from "./Icons";
import { CreateIcon, MarkIcon, StatsBarsIcon, ThreadsIcon } from "./ShIcons";

interface AppShellProps {
  screen: Screen;
  navigate: (screen: Screen) => void;
  wide: boolean;
  version: string;
  children: ReactNode;
}

// StitchHaven (phase 0.2, addendum §1): Stitch · Create · Threads · Stats.
// Settings sits at the bottom of the sidebar, and behind a gear button on
// phones (top of each section).
const NAV_ITEMS = ["library", "create", "threads", "stats"] as const;
type NavItem = (typeof NAV_ITEMS)[number] | "settings";

/** The section a screen belongs to, for the highlighted nav item. */
function sectionOf(screen: Screen): NavItem | null {
  switch (screen) {
    case "library":
    case "import":
    case "track":
    case "edit":
    case "howto":
    case "progressImport":
      return "library";
    case "create":
    case "threads":
    case "stats":
    case "settings":
      return screen;
  }
}

/**
 * Navigation shell.
 *
 * Two layouts, a single component tree: a permanent sidebar when the width
 * allows it, a bottom tab bar otherwise. The switch follows the available
 * width rather than the device model, so that an iPad's Split View is treated
 * as what it is — a narrow screen.
 */
export function AppShell({ screen, navigate, wide, version, children }: AppShellProps) {
  const t = useT();

  const current = sectionOf(screen);
  // StitchHaven (phase 0.2): the tracker is full screen, like the design;
  // its Back button returns to the Stitch section.
  const showNav = screen !== "track" && screen !== "edit"; // StitchHaven: editor is full screen too

  const label = (item: NavItem, short: boolean): string => {
    switch (item) {
      case "library":
        return t("sh.nav.stitch");
      case "create":
        return t("sh.nav.create");
      case "threads":
        return t("sh.nav.threads");
      case "stats":
        return short ? t("nav.statsShort") : t("nav.stats");
      case "settings":
        return t("nav.settings");
    }
  };

  const icon = (item: NavItem, size: number): ReactNode => {
    switch (item) {
      case "library":
        return <MarkIcon size={size} />;
      case "create":
        return <CreateIcon size={size} />;
      case "threads":
        return <ThreadsIcon size={size} />;
      case "stats":
        return <StatsBarsIcon size={size} />;
      case "settings":
        return <SettingsIcon size={size} />;
    }
  };

  return (
    <div className="app">
      {!wide && <div className="status-bar-spacer" />}

      <div className="app-body">
        {wide && showNav && (
          <nav className="sidebar" aria-label={t("app.name")}>
            <div className="sidebar-brand">
              StitchHaven
            </div>
            <button
              type="button"
              className="btn btn-primary"
              style={{ minHeight: 48, fontSize: 15, gap: 10 }}
              onClick={() => navigate("import")}
            >
              <PlusIcon size={20} />
              {t("nav.import")}
            </button>
            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              {NAV_ITEMS.map((item) => (
                <button
                  key={item}
                  type="button"
                  className="sidebar-link"
                  aria-current={current === item ? "page" : undefined}
                  onClick={() => navigate(item)}
                >
                  {icon(item, 21)}
                  {label(item, false)}
                </button>
              ))}
              <button
                type="button"
                className="sidebar-link"
                aria-current={current === "settings" ? "page" : undefined}
                onClick={() => navigate("settings")}
              >
                {icon("settings", 21)}
                {label("settings", false)}
              </button>
            </div>
            <div className="text-faint" style={{ marginTop: "auto", padding: "0 10px", fontSize: 11, lineHeight: 1.5 }}>
              {t("app.tagline")}
              <br />
              {version}
            </div>
          </nav>
        )}

        <div className="app-main">{children}</div>
      </div>

      {!wide && showNav && (
        <nav className="tabbar" aria-label={t("app.name")}>
          {NAV_ITEMS.map((item) => (
            <button
              key={item}
              type="button"
              aria-current={current === item ? "page" : undefined}
              onClick={() => navigate(item)}
            >
              {icon(item, 24)}
              {label(item, true)}
            </button>
          ))}
        </nav>
      )}
    </div>
  );
}
