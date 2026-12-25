import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { PageGuard } from "./components/PageGuard";
import "./index.css";
import "./study.css";
import "./insights.css";
import "./system.css";
import "./spaces.css";
import "./touches.css";
import { applyTheme, initialTheme } from "./services/theme";

// Before the first paint, so a dark page does not flash light
applyTheme(initialTheme());

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <PageGuard>
      <App />
    </PageGuard>
  </StrictMode>,
);
