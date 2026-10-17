// Light/dark theme (dev note #205). "system" follows the OS setting. The choice is a per-browser
// convenience, so it lives in localStorage; the resolved theme is set as <html data-theme>.

export type ThemeChoice = "system" | "light" | "dark";

const STORAGE_KEY = "theme";
const darkQuery = window.matchMedia("(prefers-color-scheme: dark)");

export function themeChoice(): ThemeChoice {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored === "light" || stored === "dark") return stored;
  } catch {
    // storage blocked (private window etc.): fall back to the system theme
  }
  return "system";
}

export function setThemeChoice(choice: ThemeChoice): void {
  try {
    if (choice === "system") localStorage.removeItem(STORAGE_KEY);
    else localStorage.setItem(STORAGE_KEY, choice);
  } catch {
    // not remembered, but still applied for this visit
  }
  applyTheme(choice);
}

function applyTheme(choice: ThemeChoice = themeChoice()): void {
  const dark = choice === "dark" || (choice === "system" && darkQuery.matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

export function initTheme(): void {
  applyTheme();
  darkQuery.addEventListener("change", () => applyTheme());
}
