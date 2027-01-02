import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, downloadFile, qs } from "../lib/api";
import { fmtDate, fmtMoney, fmtNumber, today } from "../lib/format";
import { AccountPicker } from "../components/pickers";
import { Card, Checkbox, Field, Notice, PageHeader, Select, Spinner } from "../components/ui";
import { useCostCentres } from "../lib/lookups";

type Report = { title: string; subtitle?: string; columns: { key: string; label: string; type: string }[];
  rows: { cells: Record<string, any>; kind: string; indent: number; link?: { type: string; id: number } }[]; meta?: any };

export function ReportTable({ report }: { report: Report }) {
  const navigate = useNavigate();
  const format = (value: any, type: string) => {
    if (value === null || value === undefined || value === "") return "";
    if (type === "money") return fmtMoney(value).replace("R ", "");
    if (type === "number") return typeof value === "number" ? value : fmtNumber(value, 2);
    if (type === "percent") return `${value}%`;
    if (type === "date") return fmtDate(String(value));
    return String(value);
  };
  const go = (link?: { type: string; id: number }) => {
    if (!link) return;
    const paths: Record<string, string> = { account: `/reports/general-ledger?account_id=${link.id}`, customer: `/sales/customers/${link.id}`,
      supplier: `/purchases/suppliers/${link.id}`, gl_transaction: `/accounting/ledger?txn=${link.id}`, asset: "/assets", loan: "/loans" };
    if (link.type === "account") navigate(`/reports/general-ledger?account_id=${link.id}`); else if (paths[link.type]) navigate(paths[link.type]);
  };
  return (
    <div className="overflow-x-auto">
      <table className="table">
        <thead><tr>{report.columns.map((c) => <th key={c.key} className={["money", "number", "percent"].includes(c.type) ? "text-right" : ""}>{c.label}</th>)}</tr></thead>
        <tbody>{report.rows.map((row, i) => (
          <tr key={i} onClick={() => go(row.link)} className={`${row.link ? "cursor-pointer" : ""} ${row.kind === "header" ? "bg-slate-50" : ""}
            ${row.kind === "total" ? "font-bold" : row.kind === "subtotal" ? "font-semibold" : ""}`}>
            {row.kind === "note" ? <td colSpan={report.columns.length} className="text-xs italic text-slate-600">{row.cells.name ?? row.cells.description}</td>
              : report.columns.map((c, j) => (
                <td key={c.key} className={`${["money", "number", "percent"].includes(c.type) ? "num" : c.type === "date" ? "whitespace-nowrap" : ""} ${row.kind === "total" ? "border-t-2 border-slate-300" : ""}
                  ${String(row.cells[c.key] ?? "").startsWith("-") && c.type === "money" ? "text-red-700" : ""}`}
                  style={j === 0 && row.indent ? { paddingLeft: `${0.75 + row.indent * 1.25}rem` } : undefined}>
                  {format(row.cells[c.key], c.type)}
                </td>))}
          </tr>))}</tbody>
      </table>
    </div>
  );
}

const PARAM_LABELS: Record<string, string> = { as_at: "As at", date_from: "From", date_to: "To", compare_as_at: "Compare with" };

export function ReportsPage() {
  const { key } = useParams();
  const catalogue = useQuery({ queryKey: ["report-catalogue"], queryFn: () => api.get<any[]>("/reports") });
  const search = new URLSearchParams(window.location.search);
  const [params, setParams] = useState<Record<string, any>>(() => Object.fromEntries(search.entries()));
  const definition = catalogue.data?.find((r) => r.key === key);
  const budgets = useQuery({ queryKey: ["budgets"], enabled: key === "budget-vs-actual", queryFn: () => api.get<any[]>("/budgets") });
  const { data: centres = [] } = useCostCentres();
  const query = qs(params);
  const report = useQuery({ queryKey: ["report", key, query], enabled: !!key && !!definition && (key !== "budget-vs-actual" || !!params.budget_id),
    queryFn: () => api.get<Report>(`/reports/${key}${query}`) });
  if (!key) {
    const groups = Array.from(new Set((catalogue.data ?? []).map((r) => r.group)));
    return (
      <div>
        <PageHeader title="Reports" subtitle="Financial statements follow IFRS for SMEs presentation. Every report can be exported to CSV or printed." />
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">{groups.map((group) => (
          <Card key={group} title={group}><ul className="space-y-1.5">{(catalogue.data ?? []).filter((r) => r.group === group).map((r) => (
            <li key={r.key}><Link className="link" to={`/reports/${r.key}`}>{r.title}</Link></li>))}</ul></Card>))}
          <Card title="Elsewhere"><ul className="space-y-1.5 text-sm">
            <li><Link className="link" to="/tax/vat">VAT201 return and detail</Link></li><li><Link className="link" to="/tax/income-tax">Income tax estimate</Link></li>
            <li><Link className="link" to="/assets/depreciation">Wear-and-tear schedule</Link></li><li><Link className="link" to="/payroll/irp5">IRP5 / EMP501 data</Link></li>
            <li><Link className="link" to="/sales/customers">Customer statements</Link></li><li><Link className="link" to="/settings/audit">Audit trail</Link></li></ul></Card>
        </div>
      </div>
    );
  }
  if (!definition) return <Spinner />;
  return (
    <div className="space-y-4">
      <PageHeader title={report.data?.title ?? definition.title} subtitle={report.data?.subtitle} actions={<>
        <Link className="btn-secondary" to="/reports">All reports</Link>
        <button className="btn-secondary" onClick={() => window.print()}>Print</button>
        <button className="btn-secondary" onClick={() => downloadFile(`/reports/${key}${qs({ ...params, format: "csv" })}`)}>CSV</button></>} />
      <Card className="no-print"><div className="flex flex-wrap items-end gap-3">
        {definition.params.filter((p: string) => PARAM_LABELS[p]).map((p: string) => (
          <Field key={p} label={PARAM_LABELS[p]}><input type="date" className="input min-w-36" value={params[p] ?? (p === "as_at" ? today() : "")}
            onChange={(e) => setParams({ ...params, [p]: e.target.value })} /></Field>))}
        {definition.params.includes("compare") && <Checkbox checked={params.compare === "true"} onChange={(v) => setParams({ ...params, compare: v ? "true" : "" })} label="Compare with the previous period" />}
        {definition.params.includes("account_id") && <Field label="Account"><AccountPicker className="input w-72" placeholder="All accounts" value={params.account_id ? Number(params.account_id) : null}
          onChange={(v) => setParams({ ...params, account_id: v ?? "" })} /></Field>}
        {definition.params.includes("cost_centre_id") && centres.length > 0 && <Field label="Cost centre"><Select value={params.cost_centre_id} placeholder="All" onChange={(v) => setParams({ ...params, cost_centre_id: v })}
          options={centres.map((c) => ({ value: c.id, label: `${c.code} ${c.name}` }))} /></Field>}
        {definition.params.includes("budget_id") && <>
          <Field label="Budget"><Select value={params.budget_id} placeholder="Choose" onChange={(v) => setParams({ ...params, budget_id: v })} options={(budgets.data ?? []).map((b) => ({ value: b.id, label: b.name }))} /></Field>
          <Field label="Periods"><div className="flex gap-1"><input className="input w-16" type="number" min={1} max={12} value={params.period_from ?? 1} onChange={(e) => setParams({ ...params, period_from: e.target.value })} />
            <input className="input w-16" type="number" min={1} max={12} value={params.period_to ?? 12} onChange={(e) => setParams({ ...params, period_to: e.target.value })} /></div></Field></>}
      </div></Card>
      {report.isLoading ? <Spinner label="Calculating..." /> : report.error ? <Notice kind="danger">{(report.error as Error).message}</Notice> : report.data && <>
        {report.data.meta?.balanced === false && <Notice kind="danger">The report does not balance. Check the opening balance suspense account.</Notice>}
        {report.data.meta?.reconciles === false && <Notice kind="warning">The detail does not agree with the ledger control account. Look for journals posted directly to control accounts or unposted opening balances.</Notice>}
        <Card bodyClass=""><ReportTable report={report.data} /></Card>
      </>}
    </div>
  );
}
