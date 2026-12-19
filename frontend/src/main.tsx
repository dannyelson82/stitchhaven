import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./App";
import { AuthGate } from "./components/AuthGate";
import { I18nProvider } from "./i18n";
import "./index.css";
// StitchHaven: suite look (phase 0.2), after the inherited styles.
import "./stitchhaven.css";
import { ThemeProvider } from "./lib/theme";

const container = document.getElementById("root");
if (container === null) throw new Error("Root element not found");

createRoot(container).render(
  <StrictMode>
    <ThemeProvider>
      <I18nProvider>
        <AuthGate>
          <App />
        </AuthGate>
      </I18nProvider>
    </ThemeProvider>
  </StrictMode>,
);
