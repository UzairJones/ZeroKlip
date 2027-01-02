import { useMemo } from "react";
import { Link, useParams } from "react-router-dom";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Card, PageHeader } from "../components/ui";

// The guides are the Markdown files in /docs, bundled at build time (one source of truth).
const files = import.meta.glob("../../../docs/**/*.md", { query: "?raw", import: "default", eager: true }) as Record<string, string>;

type Guide = { slug: string; title: string; group: string; body: string; order: string };

function toGuides(): Guide[] {
  return Object.entries(files).map(([path, body]) => {
    const relative = path.split("/docs/")[1];
    const parts = relative.split("/");
    const file = parts[parts.length - 1].replace(/\.md$/, "");
    const group = parts.length > 1 ? parts[0] : "overview";
    const title = (body.match(/^#\s+(.+)$/m)?.[1] ?? file).trim();
    return { slug: relative.replace(/\.md$/, "").replace(/\//g, "--"), title, group, body, order: relative };
  }).sort((a, b) => a.order.localeCompare(b.order));
}

const GROUPS: Record<string, string> = { overview: "Start here", guides: "User guides", compliance: "South African compliance", admin: "Administrators", developer: "Developers" };

export function GuidesPage() {
  const { slug } = useParams();
  const guides = useMemo(toGuides, []);
  const current = guides.find((g) => g.slug === slug) ?? guides.find((g) => g.slug === "README") ?? guides[0];
  const groups = Array.from(new Set(guides.map((g) => g.group))).sort((a, b) => Object.keys(GROUPS).indexOf(a) - Object.keys(GROUPS).indexOf(b));
  return (
    <div>
      <PageHeader title="Guides" subtitle="How to run your books in this app, and how it keeps you compliant in South Africa."
        actions={slug && <Link className="btn-secondary lg:hidden" to="/guides">All guides</Link>} />
      <div className="grid gap-4 lg:grid-cols-[260px_1fr]">
        <Card bodyClass="p-3" className={slug ? "hidden lg:block" : ""}><nav className="space-y-3 text-sm">{groups.map((group) => (
          <div key={group}><div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">{GROUPS[group] ?? group}</div>
            <ul className="space-y-0.5">{guides.filter((g) => g.group === group).map((g) => (
              <li key={g.slug}><Link to={`/guides/${g.slug}`} className={`block rounded px-2 py-1 ${g === current ? "bg-brand-50 font-medium text-brand-800" : "text-slate-700 hover:bg-slate-100"}`}>{g.title}</Link></li>))}</ul></div>))}
        </nav></Card>
        <Card>{current ? <article className="markdown max-w-4xl text-sm text-slate-800">
          <ReactMarkdown remarkPlugins={[remarkGfm]} components={{
            a: ({ href, children }) => {
              if (href && !href.startsWith("http") && href.endsWith(".md")) {
                const target = guides.find((g) => g.order.endsWith(href.replace(/^\.\.?\//, "").replace(/^.*?docs\//, "")) || g.order.endsWith(href.split("/").pop() ?? ""));
                if (target) return <Link to={`/guides/${target.slug}`}>{children}</Link>;
              }
              return <a href={href} target="_blank" rel="noreferrer noopener">{children}</a>;
            },
          }}>{current.body}</ReactMarkdown></article> : <p>No guides found.</p>}</Card>
      </div>
    </div>
  );
}
