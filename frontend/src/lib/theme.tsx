import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

export type ThemeMode = "light" | "dark" | "system";
const KEY = "zeroklip-theme";
const media = () => window.matchMedia("(prefers-color-scheme: dark)");

function readMode(): ThemeMode {
  try {
    const saved = localStorage.getItem(KEY);
    return saved === "light" || saved === "dark" ? saved : "system";
  } catch {
    return "system";
  }
}

type ThemeState = { mode: ThemeMode; dark: boolean; setMode: (mode: ThemeMode) => void; toggle: () => void };
const ThemeContext = createContext<ThemeState>({ mode: "system", dark: false, setMode: () => undefined, toggle: () => undefined });

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [mode, setModeState] = useState<ThemeMode>(readMode);
  const [systemDark, setSystemDark] = useState(() => media().matches);
  const dark = mode === "dark" || (mode === "system" && systemDark);
  // Set during render (idempotent) so that children which read theme colours
  // with themeColor() in the same render already see the new values.
  document.documentElement.classList.toggle("dark", dark);

  useEffect(() => {
    const query = media();
    const onChange = () => setSystemDark(query.matches);
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    // Always print on white paper, whatever the screen theme.
    const before = () => root.classList.remove("dark");
    const after = () => root.classList.toggle("dark", dark);
    window.addEventListener("beforeprint", before);
    window.addEventListener("afterprint", after);
    return () => { window.removeEventListener("beforeprint", before); window.removeEventListener("afterprint", after); };
  }, [dark]);

  const setMode = useCallback((next: ThemeMode) => {
    setModeState(next);
    try { if (next === "system") localStorage.removeItem(KEY); else localStorage.setItem(KEY, next); } catch { /* ignore */ }
  }, []);
  const toggle = useCallback(() => setMode(dark ? "light" : "dark"), [dark, setMode]);

  return <ThemeContext.Provider value={{ mode, dark, setMode, toggle }}>{children}</ThemeContext.Provider>;
}

export const useTheme = () => useContext(ThemeContext);

/** Reads a theme colour (as `rgb(...)`) for libraries that need a literal value, such as charts. */
export function themeColor(name: string): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue(`--c-${name}`).trim();
  return value ? `rgb(${value.split(/\s+/).join(", ")})` : "currentColor";
}
