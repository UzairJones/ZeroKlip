import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { fmtMoney, titleCase } from "../lib/format";
import { useLayer } from "../lib/phone";

// ------------------------------------------------------------------ toasts

type Toast = { id: number; kind: "success" | "error" | "info"; text: string };
const ToastContext = createContext<(kind: Toast["kind"], text: string) => void>(() => undefined);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((kind: Toast["kind"], text: string) => {
    const id = Date.now() + Math.random();
    setToasts((list) => [...list, { id, kind, text }]);
    setTimeout(() => setToasts((list) => list.filter((t) => t.id !== id)), kind === "error" ? 8000 : 4000);
  }, []);
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="no-print fixed bottom-4 right-4 z-50 flex w-96 flex-col gap-2">
        {toasts.map((t) => (
          <div key={t.id} role="status"
            className={`rounded-md border px-4 py-3 text-sm shadow-lg ${t.kind === "error" ? "border-red-200 bg-red-50 text-red-800"
              : t.kind === "success" ? "border-green-200 bg-green-50 text-green-800" : "border-slate-200 bg-surface text-slate-800"}`}>
            {t.text}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const push = useContext(ToastContext);
  return {
    success: (text: string) => push("success", text),
    error: (error: unknown) => push("error", error instanceof Error ? error.message : String(error)),
    info: (text: string) => push("info", text),
  };
}

// ------------------------------------------------------------------ layout bits

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1>{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
      </div>
      {actions && <div className="no-print flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Card({ title, actions, children, className = "", bodyClass = "card-body" }: {
  title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; bodyClass?: string;
}) {
  return (
    <div className={`card min-w-0 ${className}`}>
      {(title || actions) && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-2.5">
          <h2>{title}</h2>
          <div className="no-print flex flex-wrap items-center gap-2">{actions}</div>
        </div>
      )}
      <div className={bodyClass}>{children}</div>
    </div>
  );
}

const BADGE: Record<string, string> = {
  POSTED: "bg-green-100 text-green-800", PAID: "bg-green-100 text-green-800", COMPLETED: "bg-green-100 text-green-800",
  SUBMITTED: "bg-green-100 text-green-800", ACTIVE: "bg-green-100 text-green-800", MATCHED: "bg-green-100 text-green-800",
  ALLOCATED: "bg-green-100 text-green-800", done: "bg-green-100 text-green-800", ACCEPTED: "bg-green-100 text-green-800",
  DRAFT: "bg-slate-100 text-slate-700", NOT_PREPARED: "bg-slate-100 text-slate-700", upcoming: "bg-slate-100 text-slate-700",
  SENT: "bg-blue-100 text-blue-800", IN_PROGRESS: "bg-blue-100 text-blue-800", OPEN: "bg-blue-100 text-blue-800",
  PARTLY_PAID: "bg-amber-100 text-amber-800", UNALLOCATED: "bg-amber-100 text-amber-800", UNMATCHED: "bg-amber-100 text-amber-800",
  due_soon: "bg-amber-100 text-amber-800", CONTAINED: "bg-amber-100 text-amber-800", TEMPLATE: "bg-purple-100 text-purple-800",
  OVERDUE: "bg-red-100 text-red-800", overdue: "bg-red-100 text-red-800", REVERSED: "bg-red-100 text-red-800",
  DISPOSED: "bg-slate-200 text-slate-700", SETTLED: "bg-slate-200 text-slate-700", CONVERTED: "bg-purple-100 text-purple-800",
  DECLINED: "bg-red-100 text-red-800", CANCELLED: "bg-red-100 text-red-800", IGNORED: "bg-slate-200 text-slate-600",
  UNPAID: "bg-amber-100 text-amber-800", REFUSED: "bg-red-100 text-red-800", CLOSED: "bg-slate-200 text-slate-700",
  HIGH: "bg-red-100 text-red-800", CRITICAL: "bg-red-200 text-red-900", MEDIUM: "bg-amber-100 text-amber-800",
  LOW: "bg-slate-100 text-slate-700",
};

export function Badge({ value, label }: { value?: string | null; label?: string }) {
  if (!value) return null;
  return <span className={`badge ${BADGE[value] ?? "bg-slate-100 text-slate-700"}`}>{label ?? titleCase(value)}</span>;
}

export function Spinner({ label = "Loading..." }: { label?: string }) {
  return <div className="flex items-center gap-2 p-6 text-sm text-slate-500">
    <span className="h-4 w-4 animate-spin rounded-full border-2 border-slate-300 border-t-brand-600" />{label}</div>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-md border border-dashed border-slate-300 p-8 text-center text-sm text-slate-500">{children}</div>;
}

export function Notice({ kind = "info", children }: { kind?: "info" | "warning" | "danger" | "success"; children: ReactNode }) {
  const styles = {
    info: "border-blue-200 bg-blue-50 text-blue-900", warning: "border-amber-200 bg-amber-50 text-amber-900",
    danger: "border-red-200 bg-red-50 text-red-900", success: "border-green-200 bg-green-50 text-green-900",
  };
  return <div className={`rounded-md border px-3 py-2 text-sm ${styles[kind]}`}>{children}</div>;
}

export function Money({ value, currency = "ZAR", className = "" }: { value: unknown; currency?: string; className?: string }) {
  const negative = String(value ?? "").startsWith("-");
  return <span className={`tabular-nums ${negative ? "text-red-700" : ""} ${className}`}>{fmtMoney(value, currency)}</span>;
}

export function Stat({ label, value, sub, tone }: { label: string; value: ReactNode; sub?: ReactNode; tone?: "good" | "bad" }) {
  return (
    <div className="card card-body">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div className={`kpi mt-1 ${tone === "bad" ? "text-red-700" : tone === "good" ? "text-green-700" : ""}`}>{value}</div>
      {sub && <div className="mt-1 text-xs text-slate-500">{sub}</div>}
    </div>
  );
}

export function Tabs({ tabs, active, onChange }: { tabs: { key: string; label: ReactNode }[]; active: string; onChange: (key: string) => void }) {
  return (
    <div className="no-print mb-4 flex gap-1 border-b border-slate-200">
      {tabs.map((tab) => (
        <button key={tab.key} type="button" onClick={() => onChange(tab.key)}
          className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${active === tab.key
            ? "border-brand-600 text-brand-800" : "border-transparent text-slate-500 hover:text-slate-800"}`}>
          {tab.label}
        </button>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ modal

export function Modal({ title, open, onClose, children, footer, wide = false }: {
  title: ReactNode; open: boolean; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean;
}) {
  useLayer(open, onClose);
  useEffect(() => {
    if (!open) return;
    const handler = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-40 flex items-start justify-center overflow-y-auto bg-black/50 p-4 pt-12 backdrop-blur-[1px]" onMouseDown={onClose}>
      <div className={`card w-full ${wide ? "max-w-5xl" : "max-w-xl"}`} onMouseDown={(e) => e.stopPropagation()} role="dialog" aria-modal>
        <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
          <h2>{title}</h2>
          <button type="button" className="btn-ghost btn-sm" onClick={onClose} aria-label="Close">&times;</button>
        </div>
        <div className="max-h-[75vh] overflow-y-auto p-4">{children}</div>
        {footer && <div className="flex justify-end gap-2 border-t border-slate-100 px-4 py-3">{footer}</div>}
      </div>
    </div>
  );
}

/** A button that asks for confirmation (optionally with a typed reason). */
export function ConfirmButton({ label, title, message, onConfirm, className = "btn-secondary", needReason = false,
  reasonLabel = "Reason", disabled = false, confirmLabel = "Confirm" }: {
  label: ReactNode; title: string; message: ReactNode; onConfirm: (reason: string) => Promise<unknown> | unknown;
  className?: string; needReason?: boolean; reasonLabel?: string; disabled?: boolean; confirmLabel?: string;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [reason, setReason] = useState("");
  const toast = useToast();
  return (
    <>
      <button type="button" className={className} disabled={disabled} onClick={() => setOpen(true)}>{label}</button>
      <Modal title={title} open={open} onClose={() => setOpen(false)} footer={<>
        <button type="button" className="btn-secondary" onClick={() => setOpen(false)}>Cancel</button>
        <button type="button" className={className.includes("danger") ? "btn-danger" : "btn-primary"}
          disabled={busy || (needReason && reason.trim().length < 5)}
          onClick={async () => {
            setBusy(true);
            try { await onConfirm(reason); setOpen(false); setReason(""); } catch (e) { toast.error(e); } finally { setBusy(false); }
          }}>{busy ? "Working..." : confirmLabel}</button>
      </>}>
        <div className="space-y-3 text-sm">
          <div>{message}</div>
          {needReason && <Field label={reasonLabel}><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} autoFocus /></Field>}
        </div>
      </Modal>
    </>
  );
}

// ------------------------------------------------------------------ form fields

export function Field({ label, children, help, className = "" }: { label: ReactNode; children: ReactNode; help?: ReactNode; className?: string }) {
  return (
    <label className={`block ${className}`}>
      <span className="label">{label}</span>
      {children}
      {help && <span className="mt-1 block text-xs text-slate-500">{help}</span>}
    </label>
  );
}

export function Select({ value, onChange, options, placeholder, className = "input", disabled, label }: {
  value: string | number | null | undefined; onChange: (value: string) => void;
  options: { value: string | number; label: string }[]; placeholder?: string; className?: string; disabled?: boolean;
  /** What screen readers announce; defaults to the placeholder (e.g. "Any status"). */
  label?: string;
}) {
  return (
    <select aria-label={label ?? placeholder} className={className} value={value ?? ""} onChange={(e) => onChange(e.target.value)} disabled={disabled}>
      {placeholder !== undefined && <option value="">{placeholder}</option>}
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
}

export function Checkbox({ checked, onChange, label, help }: { checked: boolean; onChange: (v: boolean) => void; label: ReactNode; help?: ReactNode }) {
  return (
    <label className="flex items-start gap-2 text-sm">
      <input type="checkbox" className="mt-0.5 h-4 w-4 rounded border-slate-300 text-brand-700" checked={checked}
        onChange={(e) => onChange(e.target.checked)} />
      <span>{label}{help && <span className="block text-xs text-slate-500">{help}</span>}</span>
    </label>
  );
}

export function DateRange({ from, to, onChange }: { from: string; to: string; onChange: (from: string, to: string) => void }) {
  return (
    <div className="flex items-center gap-2">
      <input type="date" className="input w-36" value={from} onChange={(e) => onChange(e.target.value, to)} aria-label="From" />
      <span className="text-slate-500">to</span>
      <input type="date" className="input w-36" value={to} onChange={(e) => onChange(from, e.target.value)} aria-label="To" />
    </div>
  );
}
