import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, downloadFile, qs } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDate, fmtDateTime, fmtMoney, today, toNumber } from "../lib/format";
import { useFiscalYears } from "../lib/lookups";
import { DataTable } from "../components/DataTable";
import { ResourcePage } from "../components/ResourcePage";
import { Badge, Card, ConfirmButton, Field, Notice, PageHeader, Select, Spinner, useToast } from "../components/ui";
import { ReportTable } from "./Reports";

export function VatPage() {
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const periods = useQuery({ queryKey: ["vat-periods"], queryFn: () => api.get<any[]>("/vat/periods") });
  const [selected, setSelected] = useState<any>(null);
  // Default: the latest period that has ended and is not submitted yet (the one to file next).
  const current = selected ?? periods.data?.find((p) => p.status !== "SUBMITTED" && p.period_end < today()) ?? periods.data?.[0];
  const compute = useQuery({ queryKey: ["vat-compute", current?.period_start], enabled: !!current,
    queryFn: () => api.get<any>(`/vat/compute${qs({ period_start: current.period_start, period_end: current.period_end })}`) });
  const vatReturn = useQuery({ queryKey: ["vat-return", current?.return_id], enabled: !!current?.return_id, queryFn: () => api.get<any>(`/vat/returns/${current.return_id}`) });
  const [reference, setReference] = useState("");
  const refresh = () => { queryClient.invalidateQueries({ queryKey: ["vat-periods"] }); queryClient.invalidateQueries({ queryKey: ["vat-compute"] }); queryClient.invalidateQueries({ queryKey: ["vat-return"] }); };
  const submitted = current?.status === "SUBMITTED";
  const values = submitted && vatReturn.data?.fields ? vatReturn.data.fields : compute.data?.values;
  return (
    <div className="space-y-4">
      <PageHeader title="VAT201 returns" subtitle="Calculated from every posted VAT entry. Check it, submit it on SARS eFiling, then mark it submitted here: that locks VAT for the period and moves the balances to VAT control."
        actions={<Select label="VAT period" className="input w-72" value={current ? `${current.period_start}` : ""} onChange={(v) => setSelected(periods.data?.find((p) => p.period_start === v))}
          options={(periods.data ?? []).map((p) => ({ value: p.period_start, label: `${fmtDate(p.period_start)} to ${fmtDate(p.period_end)} (${p.status.toLowerCase().replace("_", " ")})` }))} />} />
      {!current || compute.isLoading ? <Spinner /> : compute.data && <>
        <div className="flex flex-wrap items-center gap-3">
          <Badge value={current.status} /> <span className="text-sm">eFiling due date: <b>{fmtDate(current.due_date)}</b></span>
          {submitted && vatReturn.data && <span className="text-sm text-slate-500">Submitted {fmtDateTime(vatReturn.data.submitted_at)} · SARS reference {vatReturn.data.sars_reference ?? "-"}</span>}
          <div className="ml-auto flex gap-2">
            <button className="btn-secondary" onClick={() => downloadFile(`/vat/compute${qs({ period_start: current.period_start, period_end: current.period_end, format: "csv" })}`)}>Detail CSV</button>
            {!submitted && can("tax:write") && <button className="btn-secondary" onClick={async () => { try { await api.post("/vat/returns", { period_start: current.period_start, period_end: current.period_end }); toast.success("Return prepared (snapshot saved)"); refresh(); } catch (e) { toast.error(e); } }}>Prepare</button>}
            {!submitted && current.return_id && can("tax:submit") && <ConfirmButton label="Mark as submitted" className="btn-primary" title="Mark the VAT201 as submitted on eFiling?"
              message={<div className="space-y-2"><p>Do this after you have submitted the return on SARS eFiling. Nothing with VAT can then be dated in this period
                (late items go into the next return), and output/input VAT is transferred to the VAT control account.</p>
                <Field label="SARS reference / payment reference (PRN)"><input className="input" value={reference} onChange={(e) => setReference(e.target.value)} /></Field></div>}
              onConfirm={async () => { await api.post(`/vat/returns/${current.return_id}/submit`, { sars_reference: reference || null }); refresh(); }} />}
            {submitted && can("users:manage") && <ConfirmButton label="Re-open" className="btn-secondary" title="Re-open this VAT return?" needReason reasonLabel="Reason (e.g. SARS asked for a correction)"
              message="The VAT transfer is reversed and the period unlocked. Use only to correct a return before resubmitting it." onConfirm={async (reason) => { await api.post(`/vat/returns/${current.return_id}/reopen`, { reason }); refresh(); }} />}
          </div>
        </div>
        {compute.data.warnings.map((w: string, i: number) => <Notice key={i} kind="warning">{w}</Notice>)}
        <div className="grid gap-4 lg:grid-cols-2">
          {["output", "input"].map((section) => (
            <Card key={section} title={section === "output" ? "A. Calculation of output tax" : "B. Calculation of input tax"} bodyClass="overflow-x-auto">
              <table className="table"><tbody>{compute.data.fields.filter((f: any) => f.section === section).map((f: any) => (
                <tr key={f.field} className={["13", "19"].includes(f.field) ? "font-semibold" : ""}>
                  <td className="w-12 font-mono text-xs">{f.field}</td><td className="text-xs">{f.label}</td>
                  <td className="num">{fmtMoney(values?.[f.field] ?? f.amount).replace("R ", "")}</td></tr>))}</tbody></table>
            </Card>))}
        </div>
        <Card><div className="flex items-center justify-between">
          <div><div className="label">Field 20: VAT {toNumber(values?.["20"]) < 0 ? "refundable" : "payable"}</div>
            <div className="kpi">{fmtMoney(values?.["20"])}</div></div>
          <div className="text-right text-xs text-slate-500">VAT accounts moved {fmtMoney(compute.data.ledger_net)} in the period<br />
            Credit notes are shown in {compute.data.mode === "SARS" ? "fields 18 (issued) and 12 (received), as in the SARS guide" : "the original supply fields (netted)"}</div>
        </div></Card>
        <Card title="Entries in this period" bodyClass=""><DataTable dense rows={compute.data.detail} rowKey={(r) => `${r.transaction_id}${r.tax_code}${r.base}`} columns={[
          { key: "date", label: "Date", type: "date" }, { key: "reference", label: "Reference" }, { key: "source_type", label: "Source" },
          { key: "tax_code", label: "Code" }, { key: "kind", label: "Kind" }, { key: "base", label: "Excl. VAT", type: "money" },
          { key: "tax", label: "VAT", type: "money" }, { key: "fields", label: "VAT201 fields" }]} /></Card>
      </>}
    </div>
  );
}

export function IncomeTaxPage() {
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { data: years = [] } = useFiscalYears();
  const [yearId, setYearId] = useState<number | null>(null);
  const year = yearId ?? years.find((y) => !y.is_closed)?.id ?? years[0]?.id;
  const estimate = useQuery({ queryKey: ["income-tax", year], enabled: !!year, queryFn: () => api.get<any>(`/income-tax/estimate?fiscal_year_id=${year}`) });
  const adjustments = useQuery({ queryKey: ["tax-adjustments", year], enabled: !!year, queryFn: () => api.get<any[]>(`/income-tax/adjustments?fiscal_year_id=${year}`) });
  const [form, setForm] = useState({ description: "", amount: "" });
  return (
    <div className="space-y-4">
      <PageHeader title="Income tax estimate" subtitle="A working for provisional tax (IRP6) and the ITR14: accounting profit adjusted to taxable income. Confirm it with your tax practitioner."
        actions={<Select label="Financial year" className="input w-40" value={year} onChange={(v) => setYearId(Number(v))} options={years.map((y) => ({ value: y.id, label: y.name }))} />} />
      {estimate.isLoading || !estimate.data ? <Spinner /> : <Card bodyClass=""><ReportTable report={estimate.data} /></Card>}
      <Card title="Tax adjustments (add-backs and deductions not visible in the accounts)" bodyClass="">
        <DataTable rows={adjustments.data ?? []} empty="None. Examples: s18A donations limit, legal fees of a capital nature, prepaid expenses (s23H)." columns={[
          { key: "description", label: "Description" }, { key: "amount", label: "Amount (+ add back, - deduct)", type: "money" },
          { key: "_x", label: "", sortable: false, render: (r) => can("tax:write") && <button className="btn-ghost btn-sm" onClick={async () => { await api.del(`/income-tax/adjustments/${r.id}`); queryClient.invalidateQueries({ queryKey: ["income-tax"] }); queryClient.invalidateQueries({ queryKey: ["tax-adjustments"] }); }}>Remove</button> }]} />
        {can("tax:write") && <div className="flex gap-2 p-3">
          <input className="input" placeholder="Description" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
          <input className="input w-40 text-right" placeholder="Amount" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} />
          <button className="btn-primary" onClick={async () => { try { await api.post("/income-tax/adjustments", { fiscal_year_id: year, ...form }); setForm({ description: "", amount: "" });
            queryClient.invalidateQueries({ queryKey: ["income-tax"] }); queryClient.invalidateQueries({ queryKey: ["tax-adjustments"] }); } catch (e) { toast.error(e); } }}>Add</button>
        </div>}
      </Card>
    </div>
  );
}

export function CalendarPage() {
  const { data, isLoading } = useQuery({ queryKey: ["calendar-12"], queryFn: () => api.get<any[]>("/compliance/calendar?months=13") });
  return (
    <div>
      <PageHeader title="Compliance calendar" subtitle="SARS, CIPC and Compensation Fund deadlines from your settings, moved to the previous business day around South African public holidays. Confirm filing-season dates on SARS eFiling." />
      <Card bodyClass="">{isLoading ? <Spinner /> : <DataTable rows={data ?? []} rowKey={(r) => r.title} columns={[
        { key: "due", label: "Due", type: "date" }, { key: "category", label: "Area" }, { key: "title", label: "Obligation" },
        { key: "description", label: "What to do" }, { key: "status", label: "Status", type: "badge" }]} />}</Card>
    </div>
  );
}

export function TaxCodesPage() {
  return (
    <ResourcePage<any> title="VAT codes" subtitle="Each code maps to a VAT201 field. Never change the rate of a code that has been used: add a new code (that keeps old returns correct)."
      queryKey={["tax-codes-page"]} list={() => api.get("/tax-codes?include_inactive=true")}
      columns={[{ key: "code", label: "Code" }, { key: "name", label: "Name" }, { key: "rate", label: "Rate %", type: "number" },
        { key: "direction", label: "Sales/purchases", render: (r) => r.direction === "OUTPUT" ? "Sales (output)" : "Purchases (input)" },
        { key: "vat201_field", label: "VAT201 field" }, { key: "claimable", label: "Claimable", type: "bool" }, { key: "is_active", label: "Active", type: "bool" },
        { key: "description", label: "When to use" }]}
      fields={[{ name: "code", label: "Code", createOnly: true }, { name: "name", label: "Name" }, { name: "rate", label: "Rate %", type: "money" },
        { name: "direction", label: "Direction", type: "select", options: [{ value: "OUTPUT", label: "Sales (output tax)" }, { value: "INPUT", label: "Purchases (input tax)" }], createOnly: true },
        { name: "vat201_field", label: "VAT201 field", type: "select", createOnly: true, options: ["1", "1A", "2", "2A", "3", "10", "12", "14", "14A", "15", "15A", "16", "18"].map((f) => ({ value: f, label: f })) },
        { name: "tax_only", label: "VAT-only adjustment code", type: "checkbox", createOnly: true },
        { name: "claimable", label: "Input VAT may be claimed", type: "checkbox", createOnly: true },
        { name: "is_active", label: "Active", type: "checkbox" }, { name: "description", label: "Description", type: "textarea" }]}
      defaults={{ direction: "INPUT", rate: "15", claimable: true, is_active: true }}
      create={(p) => { const { is_active: _x, ...rest } = p; return api.post("/tax-codes", rest); }}
      update={(r, p) => api.patch(`/tax-codes/${r.id}`, { name: p.name, description: p.description, is_active: p.is_active, rate: p.rate })}
      writePermission="ledger:admin" />
  );
}
