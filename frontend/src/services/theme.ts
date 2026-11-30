import { safeGetJson, safeSetJson } from "./storage";

export type Theme = "light" | "dark";

const KEY = "day2.theme";

// The saved choice, otherwise what the device is set to
export function initialTheme(): Theme {
  const saved = safeGetJson<string>(KEY);
  if (saved === "light" || saved === "dark") return saved;

  return window.matchMedia?.("(prefers-color-scheme: dark)").matches
    ? "dark"
    : "light";
}

// The styles read data-theme on <html>
export function applyTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
  document
    .querySelector('meta[name="theme-color"]')
    ?.setAttribute("content", theme === "dark" ? "#14131f" : "#f7f7fc");
}

export function saveTheme(theme: Theme): void {
  applyTheme(theme);
  safeSetJson(KEY, theme);
}
