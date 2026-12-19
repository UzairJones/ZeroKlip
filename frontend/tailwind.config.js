/** @type {import('tailwindcss').Config} */
import defaults from "tailwindcss/colors";
import plugin from "tailwindcss/plugin";

// Theme: steel-blue accent on a light ground, deep-steel "night" for the
// sidebar and dark mode, and a warm sunrise gradient as the one accent note.
// To re-brand, change the LIGHT/DARK `brand` ramps and the ROLES colours below.
//
// Every colour family the app uses is backed by CSS variables so that the same
// utility classes (text-slate-500, bg-red-100, ...) read correctly in light and
// dark mode. Light values for the status families are Tailwind's defaults.

const SHADES = ["50", "100", "200", "300", "400", "500", "600", "700", "800", "900", "950"];

const LIGHT = {
  slate: {
    50: "#f5f5f8", 100: "#ececef", 200: "#e0e0e4", 300: "#cdcdd2", 400: "#98989b", 500: "#64646a",
    600: "#555559", 700: "#3a3a3d", 800: "#28282b", 900: "#1d1f20", 950: "#121314",
  },
  brand: {
    50: "#eef6ff", 100: "#d6ebff", 200: "#b5d9fd", 300: "#94bce3", 400: "#7aa0c6", 500: "#5980a6",
    600: "#4d7197", 700: "#416180", 800: "#2c455d", 900: "#1d2d3d", 950: "#15212d",
  },
  red: defaults.red, green: defaults.green, amber: defaults.amber, blue: defaults.blue, purple: defaults.purple,
};

const DARK = {
  slate: {
    50: "#23364a", 100: "#283b50", 200: "#30465d", 300: "#3e5670", 400: "#7d90a3", 500: "#a3b1bf",
    600: "#b8c3ce", 700: "#d0d8e0", 800: "#e2e7ec", 900: "#f5f5f8", 950: "#ffffff",
  },
  brand: {
    50: "#1f3347", 100: "#243b52", 200: "#2c455d", 300: "#416180", 400: "#5980a6", 500: "#7aa0c6",
    600: "#94bce3", 700: "#b5d9fd", 800: "#d6ebff", 900: "#eef6ff", 950: "#f5faff",
  },
  red: {
    50: "#2a1517", 100: "#3b1a1d", 200: "#5c2327", 300: "#8f2f33", 400: "#dc4a4a", 500: "#ef4444",
    600: "#f05252", 700: "#f87171", 800: "#fca5a5", 900: "#fecaca", 950: "#fee2e2",
  },
  green: {
    50: "#10261b", 100: "#143323", 200: "#1d4a32", 300: "#2a6e48", 400: "#34a868", 500: "#22c55e",
    600: "#4ade80", 700: "#6ee79a", 800: "#86efac", 900: "#bbf7d0", 950: "#dcfce7",
  },
  amber: {
    50: "#2b2110", 100: "#3a2a10", 200: "#5a3f12", 300: "#8a5e15", 400: "#d99a1e", 500: "#f5a623",
    600: "#fbbf24", 700: "#fcd34d", 800: "#fde68a", 900: "#fef3c7", 950: "#fffbeb",
  },
  blue: {
    50: "#12223a", 100: "#172c4a", 200: "#1e3a63", 300: "#2c5490", 400: "#4f83d1", 500: "#60a5fa",
    600: "#7cb4fb", 700: "#93c5fd", 800: "#bfdbfe", 900: "#dbeafe", 950: "#eff6ff",
  },
  purple: {
    50: "#22173a", 100: "#2c1d4a", 200: "#3e2a66", 300: "#5b3c94", 400: "#9061d6", 500: "#a78bfa",
    600: "#b69cfb", 700: "#c4b5fd", 800: "#ddd6fe", 900: "#ede9fe", 950: "#f5f3ff",
  },
};

// Role colours (not ramps): page ground, raised surface, the always-dark
// sidebar, the solid primary button, and the sunrise gradient.
const ROLES_LIGHT = {
  page: "#f2f2f3", surface: "#ffffff", night: "#1d2d3d", "night-deep": "#15212d", "night-line": "#2c455d",
  accent: "#416180", "accent-hover": "#2c455d", "sun-gold": "#ffd66b", "sun-amber": "#f5a623", "sun-ember": "#e0621f",
};
const ROLES_DARK = {
  page: "#15212d", surface: "#1d2d3d", night: "#101a24", "night-deep": "#0c141c", "night-line": "#24384c",
  // accent: white text on it is 4.9:1 (WCAG AA)
  accent: "#4d7197", "accent-hover": "#416180", "sun-gold": "#ffe08a", "sun-amber": "#ffb340", "sun-ember": "#f07a2e",
};

const rgb = (hex) => {
  const n = parseInt(hex.slice(1), 16);
  return `${(n >> 16) & 255} ${(n >> 8) & 255} ${n & 255}`;
};

function vars(palette, roles) {
  const out = {};
  for (const [family, ramp] of Object.entries(palette)) {
    for (const shade of SHADES) if (ramp[shade]) out[`--c-${family}-${shade}`] = rgb(ramp[shade]);
  }
  for (const [role, hex] of Object.entries(roles)) out[`--c-${role}`] = rgb(hex);
  return out;
}

const colors = {};
for (const family of Object.keys(LIGHT)) {
  colors[family] = Object.fromEntries(SHADES.map((s) => [s, `rgb(var(--c-${family}-${s}) / <alpha-value>)`]));
}
for (const role of Object.keys(ROLES_LIGHT)) colors[role] = `rgb(var(--c-${role}) / <alpha-value>)`;

export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors,
      fontFamily: {
        sans: ["Barlow", "Segoe UI", "system-ui", "-apple-system", "Roboto", "Helvetica Neue", "Arial", "sans-serif"],
        display: ['"Barlow Condensed"', "Barlow", "Segoe UI", "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [
    plugin(({ addBase }) => {
      addBase({ ":root": { ...vars(LIGHT, ROLES_LIGHT), "color-scheme": "light" } });
      addBase({ ":root.dark": { ...vars(DARK, ROLES_DARK), "color-scheme": "dark" } });
    }),
  ],
};
