import { existsSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { defineConfig, mergeConfig, type Plugin } from "vite";
import tailwindcss from "tailwindcss";
import autoprefixer from "autoprefixer";
import type { Plugin as PostcssPlugin, Rule } from "postcss";
import base from "./vite.config";

// The pages for the Android app: the same ones, made for the web view of phones from 2019 (Chromium 74). npm run android puts
// them in ../android/pages, where the app's build finds them.

/** Chromium knows a gap between flex items since version 84. On an older one, phone.js marks the page with no-gap, and these
 *  margins take its place. */
function flexGap(): PostcssPlugin {
  const rules = (rule: Rule, value: string, wraps: string[], rows: string[], columns: string[]) => {
    const make = (selectors: string[], props: Record<string, string>) => selectors.length &&
      rule.parent!.insertAfter(rule, { selector: selectors.join(", "), nodes: Object.entries(props).map(([prop, v]) => ({ prop, value: v })) } as never);
    make(wraps.map((s) => `${s} > *`), { "margin-right": value, "margin-top": value });
    make(wraps, { "margin-top": `calc(-1 * ${value})` });
    make(columns.map((s) => `${s} > * + *`), { "margin-left": "0", "margin-top": value });
    make(rows.map((s) => `${s} > * + *`), { "margin-left": value });
  };
  return {
    postcssPlugin: "flex-gap",
    OnceExit(root) {
      root.walkDecls("gap", (gap) => {
        const rule = gap.parent as Rule;
        if (rule.selector.includes(".no-gap") || gap.value === "0px") return;
        const own = rule.nodes.some((n) => n.type === "decl" && n.prop === "display" && n.value.includes("flex"));
        const all = rule.selectors;
        if (own) rules(rule, gap.value, [], all.map((s) => `.no-gap ${s}`), []);
        else if (all.every((s) => s.startsWith(".gap-"))) {
          rules(rule, gap.value, all.map((s) => `.no-gap .flex-wrap${s}`), all.flatMap((s) => [`.no-gap .flex${s}:not(.flex-wrap)`, `.no-gap .inline-flex${s}`]),
            all.map((s) => `.no-gap .flex-col${s}`));
        }
      });
    },
  };
}

/** The licences of everything that ended up in the pages, in one file, which the app shows. */
function licences(): Plugin {
  return {
    name: "licences",
    generateBundle() {
      const texts = new Map<string, string>();
      for (const id of this.getModuleIds()) {
        let folder = dirname(id.replace(/^\0/, "").split("?")[0]);
        let about: { name?: string; version?: string; license?: string } = {};
        while (/node_modules[\\/]/.test(folder) && !about.version) {
          const file = join(folder, "package.json");
          if (existsSync(file)) about = JSON.parse(readFileSync(file, "utf8"));
          if (!about.version) folder = dirname(folder);
        }
        const { name, version, license } = about;
        if (!name || !version || texts.has(name)) continue;
        const files = readdirSync(folder).filter((file) => /^(licen[cs]e|notice)/i.test(file));
        texts.set(name, `${name} ${version}, ${license}\n\n${files.map((file) => readFileSync(join(folder, file), "utf8").trim()).join("\n\n")}`.trim());
      }
      this.emitFile({ type: "asset", fileName: "licences.txt", source: [...texts].sort(([a], [b]) => a.localeCompare(b)).map(([, text]) => text).join(`\n\n${"-".repeat(60)}\n\n`) + "\n" });
    },
  };
}

export default mergeConfig(base, defineConfig({
  css: { postcss: { plugins: [tailwindcss(), autoprefixer(), flexGap()] } },
  build: { outDir: "../android/pages", emptyOutDir: true, target: "chrome74", cssTarget: "chrome74" },
  plugins: [licences(), { name: "phone", transformIndexHtml: { order: "pre", handler: () => [{ tag: "script", attrs: { src: "/phone.js" }, injectTo: "head-prepend" }] } }],
}));
