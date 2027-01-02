import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link as RouterLink, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { phone, useLayer } from "../lib/phone";
import { useTheme, type ThemeMode } from "../lib/theme";
import { Logo, Wordmark } from "./Brand";
import { Icon, type IconName } from "./icons";

type NavItem = { label: string; to: string; perm?: string; keywords?: string };
type NavSection = { section: string; icon: IconName; items: NavItem[] };
type NavEntry = (NavItem & { icon: IconName }) | NavSection;

export const NAV: NavEntry[] = [
  { label: "Dashboard", to: "/", perm: "dashboard:read", icon: "home" },
  { section: "Sales", icon: "sales", items: [
    { label: "Customers", to: "/sales/customers", perm: "sales:read", keywords: "debtors clients" },
    { label: "Quotations", to: "/sales/quotes", perm: "sales:read", keywords: "quote estimate" },
    { label: "Tax invoices", to: "/sales/invoices", perm: "sales:read", keywords: "invoice bill" },
    { label: "Credit notes", to: "/sales/credit-notes", perm: "sales:read", keywords: "return" },
    { label: "Receipts and refunds", to: "/sales/receipts", perm: "sales:read", keywords: "payment received" },
    { label: "Recurring invoices", to: "/sales/recurring", perm: "sales:read", keywords: "subscription monthly" },
  ] },
  { section: "Purchases", icon: "purchases", items: [
    { label: "Suppliers", to: "/purchases/suppliers", perm: "purchases:read", keywords: "creditors vendors" },
    { label: "Purchase orders", to: "/purchases/orders", perm: "purchases:read", keywords: "po order" },
    { label: "Supplier invoices", to: "/purchases/invoices", perm: "purchases:read", keywords: "bills expenses" },
    { label: "Supplier credit notes", to: "/purchases/credit-notes", perm: "purchases:read" },
    { label: "Supplier payments", to: "/purchases/payments", perm: "purchases:read", keywords: "pay eft" },
  ] },
  { section: "Banking", icon: "bank", items: [
    { label: "Bank accounts", to: "/banking/accounts", perm: "banking:read" },
    { label: "Cashbook", to: "/banking/cashbook", perm: "banking:read", keywords: "transactions spend receive transfer" },
    { label: "Bank statements", to: "/banking/statements", perm: "banking:read", keywords: "import csv ofx qif" },
    { label: "Reconciliation", to: "/banking/reconcile", perm: "banking:read", keywords: "recon" },
    { label: "Bank rules", to: "/banking/rules", perm: "banking:read" },
  ] },
  { label: "Items and stock", to: "/inventory/items", perm: "inventory:read", icon: "box", keywords: "inventory products services" },
  { section: "Accounting", icon: "ledger", items: [
    { label: "Chart of accounts", to: "/accounting/accounts", perm: "ledger:read", keywords: "gl accounts" },
    { label: "General journals", to: "/accounting/journals", perm: "ledger:read", keywords: "journal entry" },
    { label: "General ledger", to: "/accounting/ledger", perm: "ledger:read", keywords: "transactions account enquiry" },
    { label: "Budgets", to: "/accounting/budgets", perm: "budgets:read" },
    { label: "Periods and year-end", to: "/accounting/periods", perm: "ledger:read", keywords: "close lock financial year" },
    { label: "Currencies and rates", to: "/accounting/currencies", perm: "ledger:read", keywords: "fx exchange" },
    { label: "Currency revaluation", to: "/accounting/revaluation", perm: "ledger:read", keywords: "fx unrealised" },
    { label: "Cost centres", to: "/accounting/cost-centres", perm: "ledger:read", keywords: "projects departments" },
  ] },
  { section: "Assets and loans", icon: "building", items: [
    { label: "Fixed assets", to: "/assets", perm: "assets:read", keywords: "register" },
    { label: "Depreciation", to: "/assets/depreciation", perm: "assets:read", keywords: "wear and tear" },
    { label: "Asset categories", to: "/assets/categories", perm: "assets:read" },
    { label: "Loans", to: "/loans", perm: "loans:read", keywords: "liabilities interest" },
  ] },
  { section: "Payroll", icon: "people", items: [
    { label: "Employees", to: "/payroll/employees", perm: "payroll:read", keywords: "staff" },
    { label: "Payroll runs", to: "/payroll/runs", perm: "payroll:read", keywords: "payslips salaries paye uif sdl emp201" },
    { label: "IRP5 / EMP501 data", to: "/payroll/irp5", perm: "payroll:read", keywords: "tax certificates" },
    { label: "Pay items", to: "/payroll/pay-items", perm: "payroll:read", keywords: "earnings deductions" },
  ] },
  { section: "Tax (SARS)", icon: "tax", items: [
    { label: "VAT201 returns", to: "/tax/vat", perm: "tax:read", keywords: "vat return" },
    { label: "Income tax estimate", to: "/tax/income-tax", perm: "tax:read", keywords: "irp6 itr14 provisional" },
    { label: "Compliance calendar", to: "/tax/calendar", perm: "dashboard:read", keywords: "deadlines due dates" },
    { label: "VAT codes", to: "/tax/codes", perm: "ledger:read" },
  ] },
  { label: "Reports", to: "/reports", perm: "reports:read", icon: "chart",
    keywords: "trial balance income statement balance sheet cash flow ageing" },
  { section: "Administration", icon: "settings", items: [
    { label: "Company settings", to: "/settings/company", perm: "settings:read" },
    { label: "Users and roles", to: "/settings/users", perm: "users:manage", keywords: "permissions" },
    { label: "Audit trail", to: "/settings/audit", perm: "audit:read", keywords: "log history" },
    { label: "POPIA (privacy)", to: "/privacy", perm: "privacy:read", keywords: "personal information data subject breach" },
    ...(phone ? [{ label: "This phone", to: "/phone", perm: "users:manage", keywords: "back up backup encryption key version android" }] : []),
  ] },
  { label: "Guides", to: "/guides", icon: "book", keywords: "help manual how to" },
];

const QUICK_CREATE: { label: string; to: string; perm: string }[] = [
  { label: "Tax invoice", to: "/sales/documents/new?type=INVOICE", perm: "sales:write" },
  { label: "Quotation", to: "/sales/documents/new?type=QUOTE", perm: "sales:write" },
  { label: "Receipt from customer", to: "/sales/payments/new?kind=RECEIPT", perm: "sales:write" },
  { label: "Supplier invoice", to: "/purchases/documents/new?type=SUPPLIER_INVOICE", perm: "purchases:write" },
  { label: "Payment to supplier", to: "/purchases/payments/new?kind=SUPPLIER_PAYMENT", perm: "purchases:write" },
];

const OPEN_KEY = "zeroklip-nav-open";
const flat = (entry: NavEntry): NavItem[] => ("section" in entry ? entry.items : [entry]);

/** Longest nav path that is a prefix of the current location (so /sales/documents/5 lights up nothing wrong). */
function matchItem(pathname: string, items: { item: NavItem; section?: string }[]) {
  let best: { item: NavItem; section?: string } | undefined;
  for (const entry of items) {
    const to = entry.item.to;
    const hit = to === "/" ? pathname === "/" : pathname === to || pathname.startsWith(to + "/");
    if (hit && (!best || to.length > best.item.to.length)) best = entry;
  }
  return best;
}

/** Document and payment pages live under /:module/documents|payments: map them back to their list. */
function sectionForPath(pathname: string): string | undefined {
  if (/^\/sales\//.test(pathname)) return "Sales";
  if (/^\/purchases\//.test(pathname)) return "Purchases";
  return undefined;
}

function useClickOutside(open: boolean, close: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  useLayer(open, close);
  useEffect(() => {
    if (!open) return;
    const onDown = (event: MouseEvent) => { if (ref.current && !ref.current.contains(event.target as Node)) close(); };
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") close(); };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
  }, [open, close]);
  return ref;
}

function Menu({ button, label, children, align = "right" }: {
  button: ReactNode; label: string; children: (close: () => void) => ReactNode; align?: "left" | "right";
}) {
  const [open, setOpen] = useState(false);
  const ref = useClickOutside(open, () => setOpen(false));
  return (
    <div className="relative" ref={ref}>
      <button type="button" className="btn-secondary" aria-haspopup="menu" aria-expanded={open} aria-label={label}
        title={label} onClick={() => setOpen((v) => !v)}>{button}</button>
      {open && (
        <div role="menu" className={`absolute z-40 mt-1 min-w-[13rem] overflow-hidden rounded-lg border border-slate-200 bg-surface py-1 shadow-lg ${align === "right" ? "right-0" : "left-0"}`}>
          {children(() => setOpen(false))}
        </div>
      )}
    </div>
  );
}

const menuItem = "flex w-full items-center gap-2 px-3 py-2 text-left text-sm text-slate-700 hover:bg-slate-100";

function ThemeMenu() {
  const { mode, dark, setMode } = useTheme();
  const options: { mode: ThemeMode; label: string; icon: IconName }[] = [
    { mode: "light", label: "Light", icon: "sun" }, { mode: "dark", label: "Dark", icon: "moon" },
    { mode: "system", label: "Match my device", icon: "monitor" },
  ];
  return (
    <Menu label="Theme: light or dark" button={<Icon name={dark ? "moon" : "sun"} />}>
      {(close) => <>
        <div className="px-3 pb-1 pt-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Appearance</div>
        {options.map((o) => (
          <button key={o.mode} type="button" role="menuitemradio" aria-checked={mode === o.mode} className={menuItem}
            onClick={() => { setMode(o.mode); close(); }}>
            <Icon name={o.icon} className="h-4 w-4 text-slate-500" /><span className="flex-1">{o.label}</span>
            {mode === o.mode && <Icon name="check" className="h-4 w-4 text-brand-600" />}
          </button>
        ))}
      </>}
    </Menu>
  );
}

function SideLink({ item, icon, onNavigate, active, nested }: {
  item: NavItem; icon?: IconName; onNavigate: () => void; active: boolean; nested?: boolean;
}) {
  return (
    <NavLink to={item.to} onClick={onNavigate} aria-current={active ? "page" : undefined}
      className={`group flex items-center gap-2.5 rounded-xl py-1.5 text-sm transition ${nested ? "pl-9 pr-2" : "px-2.5"} ${active
        ? "bg-white/10 font-medium text-white shadow-[inset_3px_0_0_0_rgb(var(--c-sun-amber))]"
        : "text-[#c9ddd1] hover:bg-white/5 hover:text-white"}`}>
      {icon && <Icon name={icon} className={`h-[18px] w-[18px] shrink-0 ${active ? "text-sun-amber" : "text-[#8fa99a] group-hover:text-white"}`} />}
      <span className="truncate">{item.label}</span>
    </NavLink>
  );
}

function Sidebar({ onNavigate }: { onNavigate: () => void }) {
  const { me, can } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);
  const visible = (item: NavItem) => !item.perm || can(item.perm);

  const entries = useMemo(() => NAV.map((entry) => "section" in entry
    ? { ...entry, items: entry.items.filter(visible) } : entry)
    .filter((entry) => ("section" in entry ? entry.items.length > 0 : visible(entry))),
  // eslint-disable-next-line react-hooks/exhaustive-deps
  [me]);
  const allItems = useMemo(() => entries.flatMap((entry) => flat(entry).map((item) =>
    ({ item, section: "section" in entry ? entry.section : undefined }))), [entries]);
  const current = matchItem(location.pathname, allItems);
  const currentSection = current?.section ?? (current ? undefined : sectionForPath(location.pathname));

  // One section open at a time keeps the menu short. The section holding the
  // current page opens automatically; the user's last choice is remembered.
  const [open, setOpen] = useState<string | null>(() => {
    try { return localStorage.getItem(OPEN_KEY); } catch { return null; }
  });
  useEffect(() => { if (currentSection) setOpen(currentSection); }, [currentSection]);
  useEffect(() => { try { if (open) localStorage.setItem(OPEN_KEY, open); else localStorage.removeItem(OPEN_KEY); } catch { /* ignore */ } }, [open]);

  // Ctrl+K or / jumps to the page finder.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const typing = (event.target as HTMLElement)?.closest?.("input, textarea, select, [contenteditable]");
      if ((event.key === "k" && (event.ctrlKey || event.metaKey)) || (event.key === "/" && !typing)) {
        event.preventDefault();
        searchRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const results = words.length === 0 ? [] : allItems.filter(({ item, section }) => {
    const hay = `${item.label} ${section ?? ""} ${item.keywords ?? ""}`.toLowerCase();
    return words.every((w) => hay.includes(w));
  });

  const go = (to: string) => { setQuery(""); navigate(to); onNavigate(); };

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-3 px-4 pb-3 pt-4">
        <Logo on="dark" className="h-10 w-10 shrink-0" />
        <div className="min-w-0">
          <div className="truncate font-display text-[17px] font-semibold leading-tight text-white">
            {me?.company_name ?? "ZeroKlip"}
          </div>
          <Wordmark on="dark" className="text-[13px]" />
        </div>
      </div>
      <div className="sun-bar mx-4 mb-3 h-0.5 rounded-full opacity-80" />

      <div className="px-3 pb-2">
        <label className="relative block">
          <span className="sr-only">Find a page</span>
          <Icon name="search" className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#8fa99a]" />
          <input ref={searchRef} value={query} onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && results[0]) go(results[0].item.to);
              if (e.key === "Escape") { setQuery(""); (e.target as HTMLInputElement).blur(); }
            }}
            placeholder="Find a page..."
            className="w-full rounded-full border border-night-line bg-night-deep/60 py-1.5 pl-8 pr-12 text-sm text-white placeholder:text-[#8fa99a] focus:border-[#3ddc84] focus:outline-none focus:ring-1 focus:ring-[#3ddc84]" />
          {!phone && <kbd className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 rounded border border-night-line px-1.5 text-[10px] text-[#8fa99a]">Ctrl K</kbd>}
        </label>
      </div>

      <nav className="side-scroll min-h-0 flex-1 overflow-y-auto px-3 pb-3" aria-label="Main">
        {words.length > 0 ? (
          results.length === 0 ? <p className="px-2.5 py-2 text-sm text-[#8fa99a]">No page matches "{query}".</p> : (
            <ul className="space-y-0.5">{results.map(({ item, section }) => (
              <li key={item.to}>
                <button type="button" onClick={() => go(item.to)}
                  className="flex w-full flex-col rounded-md px-2.5 py-1.5 text-left text-sm text-[#ddebe3] hover:bg-white/10">
                  <span>{item.label}</span>
                  {section && <span className="text-[11px] text-[#8fa99a]">{section}</span>}
                </button>
              </li>))}
            </ul>)
        ) : (
          <ul className="space-y-0.5">
            {entries.map((entry) => {
              if (!("section" in entry)) {
                return <li key={entry.to}><SideLink item={entry} icon={entry.icon} onNavigate={onNavigate}
                  active={current?.item.to === entry.to} /></li>;
              }
              const isOpen = open === entry.section;
              const holdsCurrent = currentSection === entry.section;
              return (
                <li key={entry.section}>
                  <button type="button" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : entry.section)}
                    className={`group flex w-full items-center gap-2.5 rounded-xl px-2.5 py-1.5 text-sm transition hover:bg-white/5 ${holdsCurrent ? "text-white" : "text-[#c9ddd1] hover:text-white"}`}>
                    <Icon name={entry.icon} className={`h-[18px] w-[18px] shrink-0 ${holdsCurrent ? "text-sun-amber" : "text-[#8fa99a] group-hover:text-white"}`} />
                    <span className="flex-1 text-left">{entry.section}</span>
                    <Icon name="chevron" className={`h-4 w-4 text-[#8fa99a] transition-transform ${isOpen ? "rotate-90" : ""}`} />
                  </button>
                  {isOpen && (
                    <ul className="mt-0.5 space-y-0.5">{entry.items.map((item) => (
                      <li key={item.to}><SideLink item={item} nested onNavigate={onNavigate} active={current?.item.to === item.to} /></li>))}
                    </ul>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </nav>

      <div className="border-t border-night-line px-4 py-3 text-[11px] leading-snug text-[#8fa99a]">
        Times in SAST · amounts in rand · POPIA
      </div>
    </div>
  );
}

export function Layout({ children }: { children?: ReactNode }) {
  const { me, can, logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();

  const crumbs = useMemo(() => {
    const items = NAV.flatMap((entry) => flat(entry).map((item) => ({ item, section: "section" in entry ? entry.section : undefined })));
    const hit = matchItem(location.pathname, items);
    if (hit) {
      const exact = location.pathname === hit.item.to;
      const last = location.pathname.split("/").pop() ?? "";
      // /reports/balance-sheet -> "Balance sheet"; /payroll/runs/7 -> "Details"
      const words = decodeURIComponent(last).replace(/^\d+[-_]?/, "").replace(/[-_]+/g, " ").trim();
      const detail = exact ? undefined : words ? words[0].toUpperCase() + words.slice(1) : "Details";
      return [hit.section, hit.item.label, detail].filter(Boolean) as string[];
    }
    const section = sectionForPath(location.pathname);
    if (section && /\/documents\//.test(location.pathname)) return [section, "Document"];
    if (section && /\/payments\//.test(location.pathname)) return [section, "Payment"];
    return [];
  }, [location.pathname]);

  useEffect(() => { document.title = crumbs.length ? `${crumbs[crumbs.length - 1]} · ZeroKlip` : "ZeroKlip"; }, [crumbs]);
  useEffect(() => { setMenuOpen(false); }, [location.pathname]);
  useLayer(menuOpen, () => setMenuOpen(false));

  const creatable = QUICK_CREATE.filter((q) => can(q.perm));
  const initials = (me?.full_name ?? "?").split(/\s+/).map((p) => p[0]).slice(0, 2).join("").toUpperCase();

  return (
    <div className="flex min-h-screen">
      {menuOpen && <button type="button" aria-label="Close menu" className="no-print fixed inset-0 z-30 cursor-default bg-black/50 md:hidden" onClick={() => setMenuOpen(false)} />}
      {/* With a key, it is made anew when it opens: some web views don't tell screen readers about a part of the page that only comes into view */}
      <aside key={menuOpen ? "open" : "closed"} className={`no-print fixed inset-y-0 left-0 z-40 w-64 shrink-0 bg-night md:visible md:sticky md:top-0 md:h-screen md:translate-x-0 ${menuOpen ? "slide-in" : "invisible -translate-x-full"}`}>
        <Sidebar onNavigate={() => setMenuOpen(false)} />
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="no-print sticky top-0 z-20 flex items-center gap-3 border-b border-slate-200 bg-surface/90 px-4 py-2 backdrop-blur">
          <button className="btn-icon md:hidden" onClick={() => setMenuOpen((v) => !v)} aria-label="Open menu" aria-expanded={menuOpen}>
            <Icon name="menu" />
          </button>
          <nav aria-label="Breadcrumb" className="flex min-w-0 flex-1 items-center gap-1.5 text-sm">
            <RouterLink to="/" className="text-slate-500 hover:text-slate-800" aria-label="Dashboard"><Icon name="home" className="h-4 w-4" /></RouterLink>
            {crumbs.map((c, i) => (
              <span key={i} className={`${i === crumbs.length - 1 ? "flex" : "hidden sm:flex"} min-w-0 items-center gap-1.5`}>
                <Icon name="chevron" className="h-3.5 w-3.5 shrink-0 text-slate-500" />
                <span className={`truncate ${i === crumbs.length - 1 ? "font-medium text-slate-900" : "text-slate-500"}`}>{c}</span>
              </span>
            ))}
          </nav>
          <div className="flex items-center gap-2">
            {creatable.length > 0 && (
              <Menu label="Create something new" button={<><Icon name="plus" className="h-4 w-4" /><span className="hidden sm:inline">New</span></>}>
                {(close) => creatable.map((q) => (
                  <button key={q.to} type="button" role="menuitem" className={menuItem} onClick={() => { close(); navigate(q.to); }}>{q.label}</button>
                ))}
              </Menu>
            )}
            <ThemeMenu />
            <Menu label="Your account" button={<>
              <span className="flex h-6 w-6 items-center justify-center rounded-full bg-brand-100 font-display text-xs font-semibold text-brand-800">{initials}</span>
              <span className="hidden max-w-[10rem] truncate lg:inline">{me?.full_name}</span>
            </>}>
              {(close) => <>
                <div className="border-b border-slate-100 px-3 pb-2 pt-1.5">
                  <div className="text-sm font-medium text-slate-900">{me?.full_name}</div>
                  <div className="text-xs text-slate-500">{me?.email} · {me?.role_label}</div>
                </div>
                <button type="button" role="menuitem" className={menuItem} onClick={() => { close(); navigate("/account"); }}>
                  <Icon name="user" className="h-4 w-4 text-slate-500" />My account and MFA</button>
                <button type="button" role="menuitem" className={menuItem} onClick={() => { close(); navigate("/guides"); }}>
                  <Icon name="book" className="h-4 w-4 text-slate-500" />Guides</button>
                <button type="button" role="menuitem" className={menuItem} onClick={() => { close(); logout(); }}>
                  <Icon name="logout" className="h-4 w-4 text-slate-500" />Sign out</button>
              </>}
            </Menu>
          </div>
        </header>
        <main className="flex-1 p-4 md:p-6">{children ?? <Outlet />}</main>
      </div>
    </div>
  );
}
