import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { PageGuard } from "./components/PageGuard";
import "@fontsource-variable/inter";
import "./index.css";
import "./study.css";
import "./insights.css";
import "./system.css";
import "./quality.css";
import "./spaces.css";
import "./menu.css";
import "./temporary.css";
import "./reminders.css";
import "./touches.css";
import { applyTheme, initialTheme } from "./services/theme";

// A page's file from before a new version was put online is gone: load the new version, once
window.addEventListener("vite:preloadError", (event) => {
  if (sessionStorage.getItem("reloaded") === "1") return; // PageGuard says what happened

  event.preventDefault();
  sessionStorage.setItem("reloaded", "1");
  window.location.reload();
});
window.setTimeout(() => sessionStorage.removeItem("reloaded"), 20_000);

// Before the first paint, so a dark page does not flash light
applyTheme(initialTheme());

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <PageGuard>
      <App />
    </PageGuard>
  </StrictMode>,
);
