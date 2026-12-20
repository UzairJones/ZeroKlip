/** @type {import('tailwindcss').Config} */
import defaults from "tailwindcss/colors";
import plugin from "tailwindcss/plugin";

// ZeroKlip brand (the ZeroKlip logo sheet and website design): money green on a soft mint ground, deep
// forest green for the sidebar and dark mode, with lime and mint as highlights. Headings and figures in
// Space Grotesk, everything else in Inter. To re-brand, change the LIGHT/DARK ramps and ROLES below.
const SHADES = ["50", "100", "200", "300", "400", "500", "600", "700", "800", "900", "950"];

const LIGHT = {
  slate: {
    50: "#f3f8f4", 100: "#eaf2ec", 200: "#d9e7de", 300: "#c3d5c9", 400: "#8fa398", 500: "#4b5e54",
    600: "#3e4f46", 700: "#2c3b33", 800: "#1a2a22", 900: "#0e1f17", 950: "#08130e",
  },
  brand: {
    50: "#f0f9f3", 100: "#e3f4e8", 200: "#c5e9d1", 300: "#9ad8af", 400: "#5fbf85", 500: "#23a063",
    600: "#0b7a4b", 700: "#0a6b42", 800: "#0b5a38", 900: "#0a3f28", 950: "#08130e",
  },
  red: defaults.red, green: defaults.green, amber: defaults.amber, blue: defaults.blue, purple: defaults.purple,
};

const DARK = {
  slate: {
    50: "#13261c", 100: "#173022", 200: "#1f3629", 300: "#2a4a38", 400: "#6f8a7c", 500: "#9fb8aa",
    600: "#b5cabe", 700: "#cbdcd2", 800: "#ddebe3", 900: "#eaf6ef", 950: "#ffffff",
  },
  brand: {
    50: "#10261a", 100: "#14301f", 200: "#1b4a30", 300: "#1f6b42", 400: "#2ea765", 500: "#3ddc84",
    600: "#5fe39a", 700: "#7deaae", 800: "#a6f0c2", 900: "#d2f8e1", 950: "#eaf6ef",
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
  page: "#f5faf6", surface: "#ffffff", night: "#08130e", "night-deep": "#04120b", "night-line": "#1f3629",
  // accent: the primary button; on-accent is the text on it (white on #0b7a4b is 5.4:1)
  accent: "#0b7a4b", "accent-hover": "#0a6b42", "on-accent": "#ffffff",
  // the highlight gradient (lime to green), also the active menu marker
  "sun-gold": "#b8f26b", "sun-amber": "#3ddc84", "sun-ember": "#0b7a4b",
};
const ROLES_DARK = {
  page: "#08130e", surface: "#102019", night: "#050d09", "night-deep": "#030906", "night-line": "#1a2e23",
  // dark text on bright green, as the website's dark theme does (10:1)
  accent: "#3ddc84", "accent-hover": "#5fe39a", "on-accent": "#04120b",
  "sun-gold": "#b8f26b", "sun-amber": "#3ddc84", "sun-ember": "#1f6b42",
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
        sans: ["Inter", "Segoe UI", "system-ui", "-apple-system", "Roboto", "Helvetica Neue", "Arial", "sans-serif"],
        display: ['"Space Grotesk"', "Inter", "Segoe UI", "system-ui", "sans-serif"],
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
