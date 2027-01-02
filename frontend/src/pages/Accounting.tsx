import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { api, qs } from "../lib/api";
import { useAuth } from "../lib/auth";
import { cents, fmtDate, fmtMoney, fromCents, today, titleCase, toNumber } from "../lib/format";
import { SUB_TYPE_LABELS, useAccounts, useCurrencies, useFiscalYears } from "../lib/lookups";
import { DataTable } from "../components/DataTable";
import { AccountPicker, CostCentrePicker, TaxCodePicker } from "../components/pickers";
import { ResourcePage } from "../components/ResourcePage";
import { Badge, Card, ConfirmButton, Field, Modal, Notice, PageHeader, Select, Spinner, useToast } from "../components/ui";

// ------------------------------------------------------------------ chart of accounts

export function AccountsPage() {
  const { data: types } = useQuery({ queryKey: ["account-types"], queryFn: () => api.get<Record<string, string[]>>("/accounts/types") });
  const allSubTypes = Object.entries(types ?? {}).flatMap(([type, subs]) => subs.map((s) => ({ value: s, label: `${type.toLowerCase()}: ${SUB_TYPE_LABELS[s] ?? s}` })));
  return (
    <ResourcePage<any> title="Chart of accounts" subtitle="System accounts (control, VAT, payroll) are used by the posting rules: they can be renamed, not deleted. Balances: assets/liabilities to date, income/expenses this financial year."
      queryKey={["accounts-page"]} list={() => api.get("/accounts?include_inactive=true&with_balances=true")}
      search={(r, q) => `${r.code} ${r.name}`.toLowerCase().includes(q)}
      columns={[
        { key: "code", label: "Code" }, { key: "name", label: "Name" }, { key: "account_type", label: "Type", render: (r) => titleCase(r.account_type) },
        { key: "sub_type", label: "Category", render: (r) => SUB_TYPE_LABELS[r.sub_type] ?? r.sub_type },
        { key: "balance", label: "Balance (Dr +)", type: "money" },
        { key: "is_system", label: "System", render: (r) => r.is_system ? <Badge value="TEMPLATE" label="system" /> : null },
        { key: "is_active", label: "Active", type: "bool" },
      ]}
      fields={[
        { name: "code", label: "Code" }, { name: "name", label: "Name" },
        { name: "account_type", label: "Type", type: "select", options: Object.keys(types ?? {}).map((t) => ({ value: t, label: titleCase(t) })), readOnlyOnEdit: false },
        { name: "sub_type", label: "Category (drives the financial statements)", type: "select", options: allSubTypes },
        { name: "default_tax_code_id", label: "Default VAT code", type: "taxcode" },
        { name: "tax_non_deductible", label: "Not deductible for income tax (added back in the tax estimate)", type: "checkbox" },
        { name: "is_active", label: "Active", type: "checkbox" },
        { name: "description", label: "Description", type: "textarea" },
      ]}
      defaults={{ account_type: "EXPENSE", sub_type: "OPERATING_EXPENSE", is_active: true }}
      create={(p) => { const { is_active: _x, ...rest } = p; return api.post("/accounts", rest); }}
      update={(r, p) => api.patch(`/accounts/${r.id}`, p)} remove={(r) => api.del(`/accounts/${r.id}`)}
      writePermission="ledger:admin" />
  );
}

// ------------------------------------------------------------------ journals

type JLine = { account_id: number | null; description: string; debit: string; credit: string; tax_code_id: number | null; cost_centre_id: number | null };
const blank = (): JLine => ({ account_id: null, description: "", debit: "", credit: "", tax_code_id: null, cost_centre_id: null });

export function JournalsPage() {
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [status, setStatus] = useState("");
  const { data, isLoading } = useQuery({ queryKey: ["journals", status], queryFn: () => api.get<{ items: any[] }>(`/journals${qs({ status, limit: 500 })}`) });
  const [journal, setJournal] = useState<any>(null);
  const totals = useMemo(() => {
    const lines: JLine[] = journal?.lines ?? [];
    const debit = lines.reduce((s, l) => s + cents(l.debit), 0), credit = lines.reduce((s, l) => s + cents(l.credit), 0);
    return { debit, credit, diff: debit - credit };
  }, [journal]);
  const editable = journal && (!journal.id || journal.status === "DRAFT");
  const setLine = (i: number, patch: Partial<JLine>) => setJournal((j: any) => ({ ...j, lines: j.lines.map((l: JLine, k: number) => (k === i ? { ...l, ...patch } : l)) }));
  async function save(post: boolean) {
    try {
      const body = { journal_date: journal.journal_date, reference: journal.reference || null, description: journal.description,
        is_opening_balance: journal.is_opening_balance, lines: journal.lines.filter((l: JLine) => l.account_id).map((l: JLine) => ({
          account_id: l.account_id, description: l.description || null, debit: l.debit ? String(l.debit).replace(/\s/g, "") : null,
          credit: l.credit ? String(l.credit).replace(/\s/g, "") : null, tax_code_id: l.tax_code_id, cost_centre_id: l.cost_centre_id })) };
      const saved = journal.id ? await api.put(`/journals/${journal.id}`, body) : await api.post("/journals", body);
      if (post) await api.post(`/journals/${saved.id}/post`);
      toast.success(post ? "Journal posted" : "Draft saved"); setJournal(null); queryClient.invalidateQueries({ queryKey: ["journals"] });
    } catch (e) { toast.error(e); }
  }
  return (
    <div>
      <PageHeader title="General journals" subtitle="Adjustments, accruals, opening balances and corrections. Customer/supplier control accounts are changed through their documents, not journals."
        actions={can("ledger:write") && <>
          <button className="btn-secondary" onClick={() => setJournal({ journal_date: today(), reference: "OPENING", description: "Opening balances (take-on)", is_opening_balance: true, lines: [blank(), blank(), blank()] })}>Opening balances</button>
          <button className="btn-primary" onClick={() => setJournal({ journal_date: today(), reference: "", description: "", is_opening_balance: false, lines: [blank(), blank()] })}>New journal</button></>} />
      <div className="mb-3"><Select className="input w-40" value={status} onChange={setStatus} placeholder="Any status" options={["DRAFT", "POSTED", "REVERSED"].map((s) => ({ value: s, label: titleCase(s) }))} /></div>
      <Card bodyClass="">{isLoading ? <Spinner /> : <DataTable rows={data?.items ?? []} onRowClick={(r) => setJournal({ ...r, lines: r.lines.map((l: any) => ({
        ...l, debit: toNumber(l.debit) ? l.debit : "", credit: toNumber(l.credit) ? l.credit : "", description: l.description ?? "" })) })} columns={[
        { key: "number", label: "Number", render: (r) => r.number ?? <span className="text-slate-500">draft</span> },
        { key: "journal_date", label: "Date", type: "date" }, { key: "reference", label: "Reference" }, { key: "description", label: "Description" },
        { key: "total_debit", label: "Amount", type: "money" }, { key: "status", label: "Status", type: "badge" },
        { key: "is_opening_balance", label: "Opening", type: "bool" },
      ]} />}</Card>
      <Modal title={journal?.number ? `Journal ${journal.number}` : journal?.is_opening_balance ? "Opening balances" : "Journal"} open={!!journal} onClose={() => setJournal(null)} wide
        footer={journal && <>
          {journal.id && journal.status === "DRAFT" && <button className="btn-danger mr-auto" onClick={async () => { await api.del(`/journals/${journal.id}`); setJournal(null); queryClient.invalidateQueries({ queryKey: ["journals"] }); }}>Delete</button>}
          {journal.status === "POSTED" && can("ledger:post") && <ConfirmButton label="Reverse" className="btn-danger" title="Reverse this journal?"
            message="A mirror journal is posted today." onConfirm={async () => { await api.post(`/journals/${journal.id}/reverse`, { reversal_date: today() }); setJournal(null); queryClient.invalidateQueries({ queryKey: ["journals"] }); }} />}
          <button className="btn-secondary" onClick={() => setJournal(null)}>Close</button>
          {editable && <button className="btn-secondary" onClick={() => save(false)}>Save draft</button>}
          {editable && can("ledger:post") && <button className="btn-primary" disabled={totals.diff !== 0 || totals.debit === 0} onClick={() => save(true)}>Save and post</button>}
        </>}>
        {journal && <div className="space-y-3">
          {journal.is_opening_balance && <Notice>Enter every balance-sheet account's balance at the take-on date (the day before you start), except customers and suppliers:
            capture their open invoices as opening-balance documents. The difference goes to 3900 Opening balance suspense, which should end at nil.</Notice>}
          <div className="grid grid-cols-3 gap-3">
            <Field label="Date"><input type="date" className="input" disabled={!editable} value={journal.journal_date} onChange={(e) => setJournal({ ...journal, journal_date: e.target.value })} /></Field>
            <Field label="Reference"><input className="input" disabled={!editable} value={journal.reference ?? ""} onChange={(e) => setJournal({ ...journal, reference: e.target.value })} /></Field>
            <Field label="Description"><input className="input" disabled={!editable} value={journal.description} onChange={(e) => setJournal({ ...journal, description: e.target.value })} /></Field>
          </div>
          <table className="table"><thead><tr><th>Account</th><th>Description</th><th className="w-40">VAT code</th><th className="w-28 text-right">Debit</th><th className="w-28 text-right">Credit</th><th /></tr></thead>
            <tbody>{journal.lines.map((l: JLine, i: number) => (
              <tr key={i}>
                <td><AccountPicker className="input-sm" disabled={!editable} value={l.account_id} filter={(a) => !["AR_CONTROL", "AP_CONTROL"].includes(a.system_key ?? "")} onChange={(v) => setLine(i, { account_id: v })} />
                  <div className="mt-1"><CostCentrePicker className="input-sm" disabled={!editable} value={l.cost_centre_id} onChange={(v) => setLine(i, { cost_centre_id: v })} /></div></td>
                <td><input className="input-sm" disabled={!editable} value={l.description} onChange={(e) => setLine(i, { description: e.target.value })} /></td>
                <td>{!journal.is_opening_balance && <TaxCodePicker className="input-sm" disabled={!editable} value={l.tax_code_id} onChange={(v) => setLine(i, { tax_code_id: v })} />}</td>
                <td><input className="input-sm text-right" disabled={!editable} value={l.debit} onChange={(e) => setLine(i, { debit: e.target.value, credit: e.target.value ? "" : l.credit })} /></td>
                <td><input className="input-sm text-right" disabled={!editable} value={l.credit} onChange={(e) => setLine(i, { credit: e.target.value, debit: e.target.value ? "" : l.debit })} /></td>
                <td>{editable && <button className="btn-ghost btn-sm" onClick={() => setJournal({ ...journal, lines: journal.lines.filter((_: any, k: number) => k !== i) })}>x</button>}</td>
              </tr>))}</tbody>
            <tfoot><tr><td colSpan={3}>{editable && <button className="btn-secondary btn-sm" onClick={() => setJournal({ ...journal, lines: [...journal.lines, blank()] })}>Add line</button>}</td>
              <td className="num font-semibold">{fmtMoney(fromCents(totals.debit))}</td><td className="num font-semibold">{fmtMoney(fromCents(totals.credit))}</td><td /></tr></tfoot>
          </table>
          {totals.diff !== 0 && <Notice kind="warning">Out of balance by {fmtMoney(fromCents(Math.abs(totals.diff)))}.</Notice>}
          <p className="text-xs text-slate-500">With a VAT code the line amount is VAT-inclusive; the VAT is split out to the VAT account when posted.</p>
        </div>}
      </Modal>
    </div>
  );
}

// ------------------------------------------------------------------ general ledger browser

export function LedgerPage() {
  const [search, setSearch] = useSearchParams();
  const [accountId, setAccountId] = useState<number | null>(null);
  const [q, setQ] = useState("");
  const params = { account_id: accountId, q, limit: 300 };
  const { data, isLoading } = useQuery({ queryKey: ["gl", params], queryFn: () => api.get<{ items: any[] }>(`/gl/transactions${qs(params)}`) });
  const selected = search.get("txn");
  const detail = useQuery({ queryKey: ["gl-txn", selected], enabled: !!selected, queryFn: () => api.get<any>(`/gl/transactions/${selected}`) });
  return (
    <div>
      <PageHeader title="General ledger" subtitle="Every posted transaction. Posted entries cannot be edited or deleted (the database enforces this); corrections are reversals." />
      <div className="mb-3 flex flex-wrap gap-2">
        <AccountPicker className="input w-80" value={accountId} onChange={setAccountId} placeholder="All accounts" />
        <input className="input w-60" placeholder="Search description or reference" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <Card bodyClass="">{isLoading ? <Spinner /> : <DataTable rows={data?.items ?? []} onRowClick={(r) => setSearch({ txn: String(r.id) })} columns={[
        { key: "id", label: "Journal #", type: "number", render: (r) => r.id }, { key: "txn_date", label: "Date", type: "date" },
        { key: "source_type", label: "Source", render: (r) => titleCase(r.source_type) }, { key: "reference", label: "Reference" },
        { key: "description", label: "Description" }, { key: "total", label: "Amount", type: "money" },
        { key: "reversed", label: "", render: (r) => r.reverses_id ? <Badge value="REVERSED" label={`reverses #${r.reverses_id}`} /> : r.reversed_by_id ? <Badge value="REVERSED" label={`reversed by #${r.reversed_by_id}`} /> : null },
      ]} />}</Card>
      <Modal title={`Journal #${selected}`} open={!!selected} onClose={() => setSearch({})} wide>
        {detail.data ? <div className="space-y-2 text-sm">
          <p>{fmtDate(detail.data.txn_date)} · {titleCase(detail.data.source_type)} · {detail.data.reference} · {detail.data.description}</p>
          <table className="table"><thead><tr><th>Account</th><th>Description</th><th className="text-right">Debit</th><th className="text-right">Credit</th><th>Foreign</th></tr></thead>
            <tbody>{detail.data.lines.map((l: any) => <tr key={l.id}><td>{l.account_code} {l.account_name}</td><td>{l.description}</td>
              <td className="num">{toNumber(l.debit) ? fmtMoney(l.debit) : ""}</td><td className="num">{toNumber(l.credit) ? fmtMoney(l.credit) : ""}</td>
              <td className="text-xs">{l.currency_code && l.currency_code !== "ZAR" ? fmtMoney(l.foreign_amount, l.currency_code) : ""}</td></tr>)}</tbody></table>
        </div> : <Spinner />}
      </Modal>
    </div>
  );
}

// ------------------------------------------------------------------ periods and year-end

export function PeriodsPage() {
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { data: years = [], isLoading } = useFiscalYears();
  const [lockDate, setLockDate] = useState("");
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["fiscal-years"] });
  const call = async (fn: () => Promise<unknown>, message: string) => { try { await fn(); toast.success(message); refresh(); } catch (e) { toast.error(e); } };
  if (isLoading) return <Spinner />;
  return (
    <div className="space-y-4">
      <PageHeader title="Periods and year-end" subtitle="Twelve monthly periods per financial year. Lock a period once its month-end is done; close the year after the annual financial statements are final."
        actions={can("ledger:admin") && <>
          <input type="date" aria-label="Lock up to date" className="input w-40" value={lockDate} onChange={(e) => setLockDate(e.target.value)} />
          <button className="btn-secondary" disabled={!lockDate} onClick={() => call(() => api.post("/periods/lock-through", { through: lockDate }), "Periods locked")}>Lock up to date</button>
          <button className="btn-primary" onClick={() => {
            const last = years[0]; const next = last ? new Date(new Date(last.end_date).getTime() + 86400000).toISOString().slice(0, 10) : today();
            call(() => api.post("/fiscal-years", { containing: next }), "Financial year created"); }}>Create next year</button></>} />
      {years.map((year) => (
        <Card key={year.id} title={<span className="flex items-center gap-2"><span>{year.name}</span> <span className="text-xs font-normal text-slate-500">{fmtDate(year.start_date)} to {fmtDate(year.end_date)}</span>
          {year.is_closed && <Badge value="CLOSED" />}</span>}
          actions={can("ledger:admin") && (year.is_closed ? (can("users:manage") &&
            <ConfirmButton label="Re-open year" className="btn-secondary btn-sm" title={`Re-open ${year.name}?`} message="Periods stay locked; unlock only those you need. This is recorded in the audit trail."
              onConfirm={() => call(() => api.post(`/fiscal-years/${year.id}/reopen`), "Year re-opened")} />)
            : <ConfirmButton label="Close year" className="btn-secondary btn-sm" title={`Close ${year.name}?`}
              message="All periods are locked and the next year is created. Profit is carried to retained earnings automatically (no closing journal is needed)."
              onConfirm={() => call(() => api.post(`/fiscal-years/${year.id}/close`), "Year closed")} />)}>
          <div className="grid grid-cols-3 gap-2 sm:grid-cols-6 lg:grid-cols-12">
            {year.periods.map((p) => (
              <button key={p.id} disabled={!can("ledger:admin") || year.is_closed}
                onClick={() => call(() => api.post(`/periods/${p.id}/${p.is_locked ? "unlock" : "lock"}`), p.is_locked ? "Unlocked" : "Locked")}
                className={`rounded-md border px-2 py-2 text-center text-xs ${p.is_locked ? "border-slate-300 bg-slate-100 text-slate-500" : "border-green-300 bg-green-50 text-green-800"}`}
                title={p.is_locked ? "Locked - click to unlock" : "Open - click to lock"}>
                <div className="font-semibold">P{p.number}</div><div>{new Date(p.start_date).toLocaleString("en-ZA", { month: "short" })}</div>
                <div>{p.is_locked ? "locked" : "open"}</div>
              </button>))}
          </div>
        </Card>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ budgets

export function BudgetsPage() {
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { data: years = [] } = useFiscalYears();
  const { data: accounts = [] } = useAccounts();
  const budgets = useQuery({ queryKey: ["budgets"], queryFn: () => api.get<any[]>("/budgets") });
  const [selected, setSelected] = useState<number | null>(null);
  const grid = useQuery({ queryKey: ["budget-grid", selected], enabled: !!selected, queryFn: () => api.get<any>(`/budgets/${selected}/grid`) });
  const [rows, setRows] = useState<Record<number, string[]>>({});
  const [creating, setCreating] = useState<any>(null);
  useEffect(() => { if (grid.data) setRows(Object.fromEntries(grid.data.rows.map((r: any) => [r.account_id, r.amounts.map(String)]))); }, [grid.data]);
  const plAccounts = accounts.filter((a) => a.account_type === "INCOME" || a.account_type === "EXPENSE");
  const setCell = (accountId: number, index: number, value: string) => setRows((r) => ({ ...r, [accountId]: (r[accountId] ?? Array(12).fill("0")).map((v, i) => (i === index ? value : v)) }));
  return (
    <div className="space-y-4">
      <PageHeader title="Budgets" subtitle="Monthly budgets per income and expense account. Compare them under Reports > Budget vs actual."
        actions={can("budgets:write") && <button className="btn-primary" onClick={() => setCreating({ name: "", fiscal_year_id: years[0]?.id })}>New budget</button>} />
      <div className="flex gap-2"><Select className="input w-80" value={selected} onChange={(v) => setSelected(v ? Number(v) : null)} placeholder="Choose a budget"
        options={(budgets.data ?? []).map((b) => ({ value: b.id, label: b.name }))} /></div>
      {selected && grid.data && (
        <Card title={grid.data.budget.name} bodyClass="overflow-x-auto" actions={can("budgets:write") && <>
          <ConfirmButton label="Delete" className="btn-secondary btn-sm" title="Delete budget?" message="The budget and its amounts are removed."
            onConfirm={async () => { await api.del(`/budgets/${selected}`); setSelected(null); queryClient.invalidateQueries({ queryKey: ["budgets"] }); }} />
          <button className="btn-primary btn-sm" onClick={async () => {
            try { await api.put(`/budgets/${selected}/grid`, { rows: Object.entries(rows).map(([id, amounts]) => ({ account_id: Number(id), amounts: amounts.map((a) => String(a || "0").replace(/\s/g, "")) })) });
              toast.success("Budget saved"); } catch (e) { toast.error(e); } }}>Save</button></>}>
          <table className="table min-w-[1400px] text-xs">
            <thead><tr><th className="w-64">Account</th>{grid.data.periods.map((p: any) => <th key={p.number} className="text-right">{new Date(p.start).toLocaleString("en-ZA", { month: "short", year: "2-digit" })}</th>)}<th className="text-right">Year</th><th /></tr></thead>
            <tbody>{plAccounts.map((a) => {
              const values = rows[a.id] ?? Array(12).fill("");
              return (<tr key={a.id}><td>{a.code} {a.name}</td>
                {values.map((v, i) => <td key={i}><input className="input-sm w-20 text-right" value={toNumber(v) ? v : ""} onChange={(e) => setCell(a.id, i, e.target.value)} /></td>)}
                <td className="num font-medium">{fmtMoney(fromCents(values.reduce((s, v) => s + cents(v), 0)))}</td>
                <td><button className="btn-ghost btn-sm" title="Spread the first month across the year" onClick={() => setRows((r) => ({ ...r, [a.id]: Array(12).fill(values[0] || "0") }))}>fill</button></td></tr>);
            })}</tbody>
          </table>
        </Card>
      )}
      <Modal title="New budget" open={!!creating} onClose={() => setCreating(null)} footer={<>
        <button className="btn-secondary" onClick={() => setCreating(null)}>Cancel</button>
        <button className="btn-primary" onClick={async () => { try { const b = await api.post("/budgets", creating); setCreating(null); queryClient.invalidateQueries({ queryKey: ["budgets"] }); setSelected(b.id); } catch (e) { toast.error(e); } }}>Create</button></>}>
        {creating && <div className="space-y-3"><Field label="Name"><input className="input" value={creating.name} onChange={(e) => setCreating({ ...creating, name: e.target.value })} /></Field>
          <Field label="Financial year"><Select value={creating.fiscal_year_id} onChange={(v) => setCreating({ ...creating, fiscal_year_id: Number(v) })} options={years.map((y) => ({ value: y.id, label: y.name }))} /></Field></div>}
      </Modal>
    </div>
  );
}

// ------------------------------------------------------------------ currencies, revaluation, cost centres

export function CurrenciesPage() {
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { data = [] } = useCurrencies();
  const [rate, setRate] = useState({ currency_code: "USD", rate_date: today(), rate: "", source: "" });
  return (
    <div className="space-y-4">
      <PageHeader title="Currencies and exchange rates" subtitle="The rand is the base currency. Rates are rand per one unit of foreign currency (e.g. USD 18.25). Use the rate on the date of the transaction (e.g. from SARS or your bank)." />
      {can("ledger:write") && <Card title="Record a rate"><div className="flex flex-wrap items-end gap-3">
        <Field label="Currency"><Select value={rate.currency_code} onChange={(v) => setRate({ ...rate, currency_code: v })} options={data.filter((c) => c.code !== "ZAR").map((c) => ({ value: c.code, label: c.code }))} /></Field>
        <Field label="Date"><input type="date" className="input" value={rate.rate_date} onChange={(e) => setRate({ ...rate, rate_date: e.target.value })} /></Field>
        <Field label="Rand per unit"><input className="input w-32 text-right" value={rate.rate} onChange={(e) => setRate({ ...rate, rate: e.target.value })} /></Field>
        <Field label="Source"><input className="input w-48" value={rate.source} onChange={(e) => setRate({ ...rate, source: e.target.value })} placeholder="e.g. FNB, SARB" /></Field>
        <button className="btn-primary" onClick={async () => { try { await api.post("/exchange-rates", { ...rate, source: rate.source || null }); toast.success("Rate saved"); queryClient.invalidateQueries({ queryKey: ["currencies"] }); } catch (e) { toast.error(e); } }}>Save rate</button>
      </div></Card>}
      <Card bodyClass=""><DataTable rows={data} rowKey={(r) => r.code} columns={[
        { key: "code", label: "Code" }, { key: "name", label: "Currency" }, { key: "symbol", label: "Symbol" },
        { key: "latest_rate", label: "Latest rate (R)", type: "number", render: (r) => r.latest_rate ? toNumber(r.latest_rate).toFixed(4) : "" },
        { key: "latest_rate_date", label: "Rate date", type: "date" },
        { key: "is_active", label: "Active", render: (r) => can("ledger:admin") && r.code !== "ZAR" ? <input type="checkbox" aria-label={`${r.code} active`} checked={r.is_active}
          onChange={async (e) => { await api.patch(`/currencies/${r.code}`, { is_active: e.target.checked }); queryClient.invalidateQueries({ queryKey: ["currencies"] }); }} /> : (r.is_active ? "Yes" : "") },
      ]} /></Card>
    </div>
  );
}

export function RevaluationPage() {
  const { can } = useAuth();
  const toast = useToast();
  const { data: currencies = [] } = useCurrencies();
  const [asAt, setAsAt] = useState(today());
  const [rates, setRates] = useState<Record<string, string>>({});
  const [preview, setPreview] = useState<any>(null);
  const foreign = currencies.filter((c) => c.code !== "ZAR" && c.is_active);
  const payload = () => ({ as_at: asAt, rates: Object.fromEntries(Object.entries(rates).filter(([, v]) => toNumber(v) > 0)) });
  return (
    <div className="space-y-4">
      <PageHeader title="Currency revaluation" subtitle="At month- or year-end, restate open foreign-currency invoices and payments at the closing rate (IFRS for SMEs s30). The adjustment is reversed the next day." />
      <Card><div className="flex flex-wrap items-end gap-3">
        <Field label="Revalue as at"><input type="date" className="input" value={asAt} onChange={(e) => setAsAt(e.target.value)} /></Field>
        {foreign.map((c) => <Field key={c.code} label={`${c.code} closing rate`}><input className="input w-28 text-right" placeholder={c.latest_rate ?? ""} value={rates[c.code] ?? ""} onChange={(e) => setRates({ ...rates, [c.code]: e.target.value })} /></Field>)}
        <button className="btn-secondary" onClick={async () => { try { setPreview(await api.post("/fx/revaluation/preview", payload())); } catch (e) { toast.error(e); } }}>Preview</button>
        {can("ledger:post") && <button className="btn-primary" disabled={!preview?.rows?.length} onClick={async () => { try { const r = await api.post("/fx/revaluation", payload()); toast.success(`Posted journal #${r.transaction_id} (reversal #${r.reversal_id})`); setPreview(null); } catch (e) { toast.error(e); } }}>Post revaluation</button>}
      </div></Card>
      {preview && <Card title={`Net effect: ${fmtMoney(preview.total)} (+ gain / - loss)`} bodyClass="">
        <DataTable rows={preview.rows} rowKey={(r) => `${r.kind}${r.number}`} columns={[
          { key: "party", label: "Customer / supplier" }, { key: "number", label: "Document" }, { key: "currency", label: "Cur." },
          { key: "outstanding", label: "Outstanding", type: "number" }, { key: "carrying", label: "Carrying (R)", type: "money" },
          { key: "revalued", label: "Revalued (R)", type: "money" }, { key: "difference", label: "Difference", type: "money" }]} />
      </Card>}
    </div>
  );
}

export function CostCentresPage() {
  return (
    <ResourcePage<any> title="Cost centres" subtitle="Optional tags on transaction lines (e.g. per product line, project or branch). Filter the income statement by cost centre."
      queryKey={["cost-centres"]} list={() => api.get("/cost-centres")}
      columns={[{ key: "code", label: "Code" }, { key: "name", label: "Name" }, { key: "is_active", label: "Active", type: "bool" }]}
      fields={[{ name: "code", label: "Code" }, { name: "name", label: "Name" }, { name: "is_active", label: "Active", type: "checkbox" }]}
      defaults={{ is_active: true }} create={(p) => api.post("/cost-centres", p)} update={(r, p) => api.put(`/cost-centres/${r.id}`, p)}
      writePermission="ledger:admin" />
  );
}

