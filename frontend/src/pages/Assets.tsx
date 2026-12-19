import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDate, fmtMoney, MONTHS, today } from "../lib/format";
import { useFiscalYears } from "../lib/lookups";
import { DataTable } from "../components/DataTable";
import { ResourcePage } from "../components/ResourcePage";
import { Card, Field, Modal, Notice, PageHeader, Select, Spinner, useToast } from "../components/ui";
import { Attachments } from "../components/Attachments";

const METHODS = [{ value: "STRAIGHT_LINE", label: "Straight-line" }, { value: "REDUCING_BALANCE", label: "Reducing balance" }, { value: "NONE", label: "Not depreciated (e.g. land)" }];

export function AssetsPage() {
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const categories = useQuery({ queryKey: ["asset-categories"], queryFn: () => api.get<any[]>("/asset-categories") });
  const [dispose, setDispose] = useState<any>(null);
  const [detail, setDetail] = useState<any>(null);
  const history = useQuery({ queryKey: ["asset-dep", detail?.id], enabled: !!detail, queryFn: () => api.get<any[]>(`/assets/${detail.id}/depreciation`) });
  const categoryName = (id: number) => categories.data?.find((c) => c.id === id)?.name ?? "";
  return (
    <ResourcePage<any> title="Fixed asset register" subtitle="Record the purchase as a supplier invoice to the asset's cost account (VAT code PC15), then add the asset here so it is depreciated each month."
      queryKey={["assets"]} list={() => api.get("/assets")}
      search={(r, q) => `${r.asset_number} ${r.name} ${r.serial_number ?? ""}`.toLowerCase().includes(q)}
      columns={[
        { key: "asset_number", label: "Asset #" }, { key: "name", label: "Description" }, { key: "category_id", label: "Category", render: (r) => categoryName(r.category_id) },
        { key: "acquisition_date", label: "Acquired", type: "date" }, { key: "cost", label: "Cost", type: "money" },
        { key: "accumulated", label: "Acc. depreciation", type: "money" }, { key: "book_value", label: "Book value", type: "money" },
        { key: "last_depreciated", label: "Depreciated to", type: "date" }, { key: "status", label: "Status", type: "badge" },
      ]}
      fields={[
        { name: "name", label: "Description" }, { name: "category_id", label: "Category", type: "select", numeric: true,
          options: (categories.data ?? []).map((c) => ({ value: c.id, label: c.name })), readOnlyOnEdit: true },
        { name: "acquisition_date", label: "Acquisition date", type: "date", readOnlyOnEdit: true },
        { name: "cost", label: "Cost excl. VAT (R)", type: "money", readOnlyOnEdit: true },
        { name: "residual_value", label: "Residual value (R)", type: "money" },
        { name: "method", label: "Depreciation method (blank = category)", type: "select", options: METHODS, createOnly: true },
        { name: "useful_life_months", label: "Useful life in months (blank = category)", type: "number" },
        { name: "reducing_rate", label: "Reducing-balance rate % per year", type: "number" },
        { name: "depreciation_start_date", label: "Depreciate from (blank = acquisition date)", type: "date", readOnlyOnEdit: true },
        { name: "opening_accumulated", label: "Depreciation before take-on (R)", type: "money", readOnlyOnEdit: true, help: "For assets brought in with opening balances" },
        { name: "tax_write_off_years", label: "SARS write-off period (years)", type: "number", help: "Interpretation Note 47; blank = category" },
        { name: "tax_opening_allowances", label: "Wear-and-tear claimed before take-on (R)", type: "money", createOnly: true },
        { name: "serial_number", label: "Serial number" }, { name: "location", label: "Location / custodian" },
        { name: "notes", label: "Notes", type: "textarea" },
      ]}
      defaults={{ acquisition_date: today(), residual_value: "0" }}
      create={(p) => api.post("/assets", p)}
      update={(r, p) => { const keep = ["name", "residual_value", "useful_life_months", "reducing_rate", "tax_write_off_years", "serial_number", "location", "notes"];
        return api.patch(`/assets/${r.id}`, Object.fromEntries(Object.entries(p).filter(([k]) => keep.includes(k)))); }}
      writePermission="assets:write"
      rowActions={(r) => <>
        <button className="btn-ghost btn-sm" onClick={() => setDetail(r)}>Details</button>
        {r.status === "ACTIVE" && can("assets:post") && <button className="btn-secondary btn-sm" onClick={() => setDispose({ asset: r, disposal_date: today(), proceeds: "", notes: "" })}>Dispose</button>}</>}>
      <Modal title={`Dispose of ${dispose?.asset?.name ?? ""}`} open={!!dispose} onClose={() => setDispose(null)} footer={<>
        <button className="btn-secondary" onClick={() => setDispose(null)}>Cancel</button>
        <button className="btn-danger" onClick={async () => { try { await api.post(`/assets/${dispose.asset.id}/dispose`, { disposal_date: dispose.disposal_date,
          proceeds: dispose.proceeds || null, notes: dispose.notes || null }); toast.success("Disposed"); setDispose(null); queryClient.invalidateQueries({ queryKey: ["assets"] }); } catch (e) { toast.error(e); } }}>Dispose</button></>}>
        {dispose && <div className="space-y-3 text-sm">
          <Notice>Depreciation is brought up to date, then cost and accumulated depreciation are removed and the book value goes to
            "Profit/(loss) on disposal". Invoice the buyer separately to that account with VAT code SC15 (VAT201 field 1A).</Notice>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Disposal date"><input type="date" className="input" value={dispose.disposal_date} onChange={(e) => setDispose({ ...dispose, disposal_date: e.target.value })} /></Field>
            <Field label="Selling price excl. VAT (for the tax schedule)"><input className="input text-right" value={dispose.proceeds} onChange={(e) => setDispose({ ...dispose, proceeds: e.target.value })} /></Field>
            <Field label="Notes" className="col-span-2"><input className="input" value={dispose.notes} onChange={(e) => setDispose({ ...dispose, notes: e.target.value })} /></Field>
          </div></div>}
      </Modal>
      <Modal title={`${detail?.asset_number ?? ""} ${detail?.name ?? ""}`} open={!!detail} onClose={() => setDetail(null)} wide>
        {detail && <div className="space-y-4">
          <div className="grid grid-cols-2 gap-2 text-sm md:grid-cols-4">
            <div><div className="label">Method</div>{METHODS.find((m) => m.value === detail.method)?.label}</div>
            <div><div className="label">Useful life</div>{detail.useful_life_months} months</div>
            <div><div className="label">SARS write-off</div>{detail.tax_write_off_years ? `${detail.tax_write_off_years} years` : "-"}</div>
            <div><div className="label">Serial</div>{detail.serial_number ?? "-"}</div>
          </div>
          <DataTable rows={history.data ?? []} rowKey={(r) => r.period_end} empty="Not depreciated yet." columns={[
            { key: "period_end", label: "Month", type: "date" }, { key: "amount", label: "Depreciation", type: "money" }, { key: "run_id", label: "Run #" }]} />
          <Attachments entityType="asset" entityId={detail.id} canWrite={can("assets:write")} />
        </div>}
      </Modal>
    </ResourcePage>
  );
}

export function DepreciationPage() {
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const now = new Date();
  const [period, setPeriod] = useState({ year: now.getFullYear(), month: now.getMonth() === 0 ? 12 : now.getMonth() });
  const preview = useQuery({ queryKey: ["dep-preview", period], queryFn: () => api.get<any>(`/depreciation/preview?year=${period.year}&month=${period.month}`) });
  const runs = useQuery({ queryKey: ["dep-runs"], queryFn: () => api.get<any[]>("/depreciation/runs") });
  const { data: years = [] } = useFiscalYears();
  const [yearId, setYearId] = useState<number | null>(null);
  const schedule = useQuery({ queryKey: ["tax-schedule", yearId], enabled: !!yearId, queryFn: () => api.get<any>(`/assets-tax-schedule?fiscal_year_id=${yearId}`) });
  return (
    <div className="space-y-4">
      <PageHeader title="Depreciation" subtitle="Run depreciation at each month-end. Months that were missed are caught up automatically." />
      <Card title="Monthly depreciation run" actions={<>
        <Select label="Month" className="input w-36" value={period.month} onChange={(v) => setPeriod({ ...period, month: Number(v) })} options={MONTHS.map((m, i) => ({ value: i + 1, label: m }))} />
        <input aria-label="Year" className="input w-24" type="number" value={period.year} onChange={(e) => setPeriod({ ...period, year: Number(e.target.value) })} />
        {can("assets:post") && <button className="btn-primary" disabled={!preview.data?.rows?.length} onClick={async () => {
          try { const r = await api.post("/depreciation/run", period); toast.success(`Posted ${fmtMoney(r.total)}`); queryClient.invalidateQueries(); } catch (e) { toast.error(e); } }}>Post depreciation</button>}
      </>} bodyClass="">
        {preview.isLoading ? <Spinner /> : <DataTable rows={preview.data?.rows ?? []} rowKey={(r) => r.asset_id} empty="Nothing to depreciate up to this month." columns={[
          { key: "asset_number", label: "Asset #" }, { key: "name", label: "Description" }, { key: "months", label: "Months", type: "number", render: (r) => r.months },
          { key: "amount", label: "Depreciation", type: "money" }]} footer={preview.data?.rows?.length ? <tr><td colSpan={3} className="text-right font-semibold">Total</td><td className="num font-semibold">{fmtMoney(preview.data.total)}</td></tr> : undefined} />}
      </Card>
      <Card title="SARS wear-and-tear schedule (s11(e))" actions={<Select className="input w-40" value={yearId} onChange={(v) => setYearId(v ? Number(v) : null)} placeholder="Choose a year"
        options={years.map((y) => ({ value: y.id, label: y.name }))} />} bodyClass="">
        {!yearId ? <p className="p-4 text-sm text-slate-500">Choose the year of assessment. Allowances use Interpretation Note 47 periods, apportioned by months in use; items under R7 000 are written off in full.</p>
          : schedule.isLoading ? <Spinner /> : <DataTable rows={schedule.data?.rows ?? []} rowKey={(r) => r.asset_id} dense columns={[
            { key: "asset_number", label: "Asset #" }, { key: "name", label: "Description" }, { key: "acquisition_date", label: "Acquired", type: "date" },
            { key: "cost", label: "Cost", type: "money" }, { key: "write_off_years", label: "Years", render: (r) => r.small_item ? "small item" : r.write_off_years ?? "-" },
            { key: "opening_tax_value", label: "Opening tax value", type: "money" }, { key: "allowance", label: "Allowance", type: "money" },
            { key: "closing_tax_value", label: "Closing tax value", type: "money" }, { key: "book_value", label: "Book value", type: "money" },
            { key: "temporary_difference", label: "Temporary difference", type: "money" }, { key: "recoupment", label: "Recoupment", type: "money" }]} />}
      </Card>
      <Card title="Previous runs" bodyClass=""><DataTable rows={runs.data ?? []} columns={[
        { key: "period_end", label: "Up to", type: "date" }, { key: "total", label: "Total", type: "money" },
        { key: "is_disposal", label: "Disposal", type: "bool" }, { key: "gl_transaction_id", label: "Journal #" },
        { key: "created_at", label: "Posted", render: (r) => fmtDate(r.created_at) }]} /></Card>
    </div>
  );
}

export function AssetCategoriesPage() {
  return (
    <ResourcePage<any> title="Asset categories" subtitle="Accounting depreciation defaults and the SARS write-off period (Interpretation Note 47) per class of asset."
      queryKey={["asset-categories"]} list={() => api.get("/asset-categories")}
      columns={[{ key: "name", label: "Category" }, { key: "method", label: "Method", render: (r) => METHODS.find((m) => m.value === r.method)?.label },
        { key: "useful_life_months", label: "Life (months)", type: "number", render: (r) => r.useful_life_months },
        { key: "tax_write_off_years", label: "SARS years", render: (r) => r.tax_write_off_years ?? "-" }, { key: "is_active", label: "Active", type: "bool" }]}
      fields={[{ name: "name", label: "Name" }, { name: "asset_account_id", label: "Cost account", type: "account", accountFilter: (a) => a.sub_type === "FIXED_ASSET" },
        { name: "accumulated_account_id", label: "Accumulated depreciation account", type: "account", accountFilter: (a) => a.sub_type === "ACCUMULATED_DEPRECIATION" },
        { name: "expense_account_id", label: "Depreciation expense account", type: "account", accountFilter: (a) => a.account_type === "EXPENSE" },
        { name: "method", label: "Method", type: "select", options: METHODS }, { name: "useful_life_months", label: "Useful life (months)", type: "number" },
        { name: "reducing_rate", label: "Reducing-balance rate % per year", type: "number" },
        { name: "tax_write_off_years", label: "SARS write-off period (years)", type: "number" }, { name: "is_active", label: "Active", type: "checkbox" }]}
      defaults={{ method: "STRAIGHT_LINE", useful_life_months: 36, is_active: true }}
      create={(p) => api.post("/asset-categories", p)} update={(r, p) => api.put(`/asset-categories/${r.id}`, p)} writePermission="assets:write" />
  );
}
