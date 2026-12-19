import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, downloadFile, qs } from "../lib/api";
import { useAuth } from "../lib/auth";
import { cents, fmtDate, fmtMoney, fromCents, today, toNumber } from "../lib/format";
import { useBanks, useMeta } from "../lib/lookups";
import { DataTable } from "../components/DataTable";
import { AccountPicker, BankPicker, CostCentrePicker, TaxCodePicker, useAccountName } from "../components/pickers";
import { ResourcePage } from "../components/ResourcePage";
import { Badge, Card, Checkbox, ConfirmButton, Field, Modal, Money, Notice, PageHeader, Select, Spinner, useToast } from "../components/ui";

// ------------------------------------------------------------------ bank accounts

export function BankAccountsPage() {
  const { can } = useAuth();
  const { data: meta } = useMeta();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [transfer, setTransfer] = useState<any>(null);
  const banks = Object.keys(meta?.bank_branch_codes ?? {});
  return (
    <ResourcePage<any> title="Bank accounts" subtitle="Each bank, card or petty-cash account has its own ledger account. Numbers are stored encrypted."
      queryKey={["banks"]} list={() => api.get("/banking/accounts?include_inactive=true")}
      columns={[
        { key: "name", label: "Name" }, { key: "bank_name", label: "Bank" }, { key: "account_number", label: "Account number" },
        { key: "account_type", label: "Type" }, { key: "balance", label: "Ledger balance", type: "money" },
        { key: "last_reconciled", label: "Reconciled to", type: "date" }, { key: "unmatched_lines", label: "Unmatched lines", type: "number",
          render: (r) => r.unmatched_lines || "" },
        { key: "is_active", label: "Active", type: "bool" },
      ]}
      fields={[
        { name: "name", label: "Name", placeholder: "e.g. FNB Business current account" },
        { name: "account_type", label: "Type", type: "select", options: ["CHEQUE", "SAVINGS", "CREDIT_CARD", "CASH", "OTHER"].map((v) => ({ value: v, label: v.replace("_", " ").toLowerCase() })) },
        { name: "bank_name", label: "Bank", type: "select", options: banks.map((b) => ({ value: b, label: b })), placeholder: "(other)" },
        { name: "branch_code", label: "Branch code", help: "Universal branch code is filled in for the main banks" },
        { name: "account_number", label: "Account number", help: "Shown masked; type a new number to replace it" },
        { name: "account_id", label: "Ledger account (leave blank to create one)", type: "account", createOnly: true,
          accountFilter: (a) => ["BANK", "CREDIT_CARD"].includes(a.sub_type) },
        { name: "is_active", label: "Active", type: "checkbox" },
      ]}
      defaults={{ account_type: "CHEQUE", is_active: true }}
      create={(p) => { const { is_active: _ignored, ...rest } = p; if (rest.bank_name && !rest.branch_code) rest.branch_code = meta?.bank_branch_codes?.[rest.bank_name]; return api.post("/banking/accounts", rest); }}
      update={(row, p) => { const { account_id: _a, ...rest } = p; return api.patch(`/banking/accounts/${row.id}`, rest); }}
      writePermission="ledger:admin"
      headerActions={can("banking:post") && <button className="btn-secondary" onClick={() => setTransfer({ amount: "", transfer_date: today() })}>Transfer between accounts</button>}>
      <Modal title="Transfer between accounts" open={!!transfer} onClose={() => setTransfer(null)} footer={<>
        <button className="btn-secondary" onClick={() => setTransfer(null)}>Cancel</button>
        <button className="btn-primary" onClick={async () => {
          try { await api.post("/banking/transfers", transfer); toast.success("Transfer posted"); setTransfer(null); queryClient.invalidateQueries({ queryKey: ["banks"] }); }
          catch (e) { toast.error(e); } }}>Post transfer</button></>}>
        {transfer && <div className="grid grid-cols-2 gap-3">
          <Field label="From"><BankPicker value={transfer.from_bank_account_id} onChange={(v) => setTransfer({ ...transfer, from_bank_account_id: v })} /></Field>
          <Field label="To"><BankPicker value={transfer.to_bank_account_id} onChange={(v) => setTransfer({ ...transfer, to_bank_account_id: v })} /></Field>
          <Field label="Amount (R)"><input className="input text-right" value={transfer.amount} onChange={(e) => setTransfer({ ...transfer, amount: e.target.value })} /></Field>
          <Field label="Date"><input type="date" className="input" value={transfer.transfer_date} onChange={(e) => setTransfer({ ...transfer, transfer_date: e.target.value })} /></Field>
          <Field label="Reference" className="col-span-2"><input className="input" value={transfer.reference ?? ""} onChange={(e) => setTransfer({ ...transfer, reference: e.target.value })} /></Field>
        </div>}
      </Modal>
    </ResourcePage>
  );
}

// ------------------------------------------------------------------ cashbook

type CashLine = { account_id: number | null; description: string; amount: string; tax_code_id: number | null; cost_centre_id: number | null };

export function CashbookPage() {
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const accountName = useAccountName();
  const [bank, setBank] = useState<number | null>(null);
  const [status, setStatus] = useState("");
  const params = { bank_account_id: bank, status, limit: 500 };
  const { data, isLoading } = useQuery({ queryKey: ["cashbook", params], queryFn: () => api.get<{ items: any[] }>(`/banking/cashbook${qs(params)}`) });
  const [entry, setEntry] = useState<any>(null);
  function start(row?: any) {
    setEntry(row ? { ...row, lines: row.lines.map((l: any) => ({ ...l })) } : { kind: "PAYMENT", bank_account_id: bank, entry_date: today(),
      payee: "", reference: "", description: "", lines: [{ account_id: null, description: "", amount: "", tax_code_id: null, cost_centre_id: null }] });
  }
  async function save(post: boolean) {
    try {
      const body = { kind: entry.kind, bank_account_id: entry.bank_account_id, entry_date: entry.entry_date, payee: entry.payee || null,
        reference: entry.reference || null, description: entry.description || null, post,
        lines: entry.lines.map((l: CashLine) => ({ account_id: l.account_id, description: l.description || null, amount: String(l.amount).replace(/\s/g, ""),
          tax_code_id: l.tax_code_id, cost_centre_id: l.cost_centre_id })) };
      if (entry.id) { await api.put(`/banking/cashbook/${entry.id}`, body); if (post) await api.post(`/banking/cashbook/${entry.id}/post`); }
      else await api.post("/banking/cashbook", body);
      toast.success(post ? "Posted" : "Draft saved"); setEntry(null); queryClient.invalidateQueries({ queryKey: ["cashbook"] });
    } catch (e) { toast.error(e); }
  }
  const total = entry ? entry.lines.reduce((s: number, l: CashLine) => s + cents(l.amount), 0) : 0;
  const setLine = (i: number, patch: Partial<CashLine>) => setEntry((e: any) => ({ ...e, lines: e.lines.map((l: CashLine, j: number) => (j === i ? { ...l, ...patch } : l)) }));
  return (
    <div>
      <PageHeader title="Cashbook" subtitle="Bank receipts and payments that are not customer or supplier settlements: bank charges, interest, SARS payments, sundry income. Amounts include VAT."
        actions={can("banking:write") && <button className="btn-primary" onClick={() => start()}>New entry</button>} />
      <div className="mb-3 flex gap-2"><BankPicker className="input w-64" value={bank} onChange={setBank} placeholder="All bank accounts" />
        <Select className="input w-36" value={status} onChange={setStatus} placeholder="Any status" options={["DRAFT", "POSTED", "REVERSED"].map((s) => ({ value: s, label: s.toLowerCase() }))} /></div>
      <Card bodyClass="">{isLoading ? <Spinner /> : <DataTable rows={data?.items ?? []} onRowClick={(r) => r.status === "DRAFT" && can("banking:write") ? start(r) : setEntry({ ...r, view: true })} columns={[
        { key: "number", label: "Number", render: (r) => r.number ?? <span className="text-slate-500">draft</span> },
        { key: "entry_date", label: "Date", type: "date" }, { key: "kind", label: "Type", render: (r) => r.kind.toLowerCase() },
        { key: "payee", label: "Payee" }, { key: "description", label: "Description" }, { key: "reference", label: "Reference" },
        { key: "total", label: "Amount", render: (r) => <Money value={r.kind === "PAYMENT" ? `-${r.total}` : r.total} />, className: "num" },
        { key: "status", label: "Status", type: "badge" },
      ]} />}</Card>
      <Modal title={entry?.view ? `Cashbook entry ${entry.number}` : entry?.id ? "Edit cashbook entry" : "New cashbook entry"} open={!!entry} onClose={() => setEntry(null)} wide
        footer={entry && (entry.view ? <>
          {entry.status === "POSTED" && can("banking:post") && <ConfirmButton label="Reverse" className="btn-danger" title="Reverse entry" needReason
            message="A mirror entry is posted today." onConfirm={async (reason) => { await api.post(`/banking/cashbook/${entry.id}/reverse`, { reversal_date: today(), reason });
              setEntry(null); queryClient.invalidateQueries({ queryKey: ["cashbook"] }); }} />}
          <button className="btn-secondary" onClick={() => setEntry(null)}>Close</button></> : <>
          {entry.id && <button className="btn-danger mr-auto" onClick={async () => { await api.del(`/banking/cashbook/${entry.id}`); setEntry(null); queryClient.invalidateQueries({ queryKey: ["cashbook"] }); }}>Delete</button>}
          <button className="btn-secondary" onClick={() => save(false)}>Save draft</button>
          {can("banking:post") && <button className="btn-primary" onClick={() => save(true)}>Save and post</button>}</>)}>
        {entry && (entry.view ? (
          <div className="space-y-2 text-sm">
            <p>{entry.kind.toLowerCase()} · {fmtDate(entry.entry_date)} · {entry.payee} · <Badge value={entry.status} /></p>
            <table className="table"><thead><tr><th>Account</th><th>Description</th><th className="text-right">Amount</th><th className="text-right">VAT</th></tr></thead>
              <tbody>{entry.lines.map((l: any) => <tr key={l.id}><td>{accountName(l.account_id)}</td><td>{l.description}</td><td className="num">{fmtMoney(l.amount)}</td><td className="num">{fmtMoney(l.tax_amount)}</td></tr>)}</tbody></table>
          </div>
        ) : (
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Field label="Type"><Select value={entry.kind} onChange={(v) => setEntry({ ...entry, kind: v })} options={[{ value: "PAYMENT", label: "Payment (money out)" }, { value: "RECEIPT", label: "Receipt (money in)" }]} /></Field>
              <Field label="Bank account"><BankPicker value={entry.bank_account_id} onChange={(v) => setEntry({ ...entry, bank_account_id: v })} /></Field>
              <Field label="Date"><input type="date" className="input" value={entry.entry_date} onChange={(e) => setEntry({ ...entry, entry_date: e.target.value })} /></Field>
              <Field label="Payee / payer"><input className="input" value={entry.payee ?? ""} onChange={(e) => setEntry({ ...entry, payee: e.target.value })} /></Field>
              <Field label="Reference"><input className="input" value={entry.reference ?? ""} onChange={(e) => setEntry({ ...entry, reference: e.target.value })} /></Field>
              <Field label="Description" className="md:col-span-3"><input className="input" value={entry.description ?? ""} onChange={(e) => setEntry({ ...entry, description: e.target.value })} /></Field>
            </div>
            <table className="table"><thead><tr><th>Account</th><th>Description</th><th className="w-48">VAT code</th><th className="w-32 text-right">Amount incl. VAT</th><th /></tr></thead>
              <tbody>{entry.lines.map((l: CashLine, i: number) => (
                <tr key={i}>
                  <td><AccountPicker className="input-sm" value={l.account_id} filter={(a) => !["BANK", "CREDIT_CARD", "RECEIVABLE", "PAYABLE"].includes(a.sub_type)} onChange={(v) => setLine(i, { account_id: v })} />
                    <div className="mt-1"><CostCentrePicker className="input-sm" value={l.cost_centre_id} onChange={(v) => setLine(i, { cost_centre_id: v })} /></div></td>
                  <td><input className="input-sm" value={l.description ?? ""} onChange={(e) => setLine(i, { description: e.target.value })} /></td>
                  <td><TaxCodePicker className="input-sm" value={l.tax_code_id} onChange={(v) => setLine(i, { tax_code_id: v })} /></td>
                  <td><input className="input-sm text-right" value={l.amount} onChange={(e) => setLine(i, { amount: e.target.value })} /></td>
                  <td><button className="btn-ghost btn-sm" onClick={() => setEntry({ ...entry, lines: entry.lines.filter((_: any, j: number) => j !== i) })}>x</button></td>
                </tr>))}</tbody></table>
            <div className="flex justify-between"><button className="btn-secondary btn-sm" onClick={() => setEntry({ ...entry, lines: [...entry.lines, { account_id: null, description: "", amount: "", tax_code_id: null, cost_centre_id: null }] })}>Add line</button>
              <b>Total {fmtMoney(fromCents(total))}</b></div>
          </div>
        ))}
      </Modal>
    </div>
  );
}

// ------------------------------------------------------------------ statements

export function StatementsPage() {
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { data: banks = [] } = useBanks();
  const [bank, setBank] = useState<number | null>(null);
  const [status, setStatus] = useState("UNMATCHED");
  useEffect(() => { if (!bank && banks.length) setBank(banks[0].id); }, [banks, bank]);
  const lines = useQuery({ queryKey: ["statement-lines", bank, status], enabled: !!bank,
    queryFn: () => api.get<any[]>(`/banking/statements/lines${qs({ bank_account_id: bank, status })}`) });
  const [importing, setImporting] = useState<{ file: File; format: string; preview?: any; mapping: Record<string, any> } | null>(null);
  const [book, setBook] = useState<any>(null);
  const [match, setMatch] = useState<any>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const refresh = () => { queryClient.invalidateQueries({ queryKey: ["statement-lines"] }); queryClient.invalidateQueries({ queryKey: ["banks"] }); };

  async function chooseFile(file?: File) {
    if (!file) return;
    const lower = file.name.toLowerCase();
    const format = lower.endsWith(".ofx") || lower.endsWith(".qfx") ? "ofx" : lower.endsWith(".qif") ? "qif" : "csv";
    const state: any = { file, format, mapping: {} };
    if (format === "csv") {
      try { state.preview = await api.upload("/banking/statements/preview", file); } catch (e) { toast.error(e); return; }
    }
    setImporting(state);
  }
  async function runImport() {
    if (!importing || !bank) return;
    try {
      const mapping = Object.fromEntries(Object.entries(importing.mapping).filter(([, v]) => v !== "" && v !== null && v !== undefined));
      const result = await api.upload(`/banking/statements/import${qs({ bank_account_id: bank, file_format: importing.format,
        filename: importing.file.name, mapping: Object.keys(mapping).length ? JSON.stringify(mapping) : undefined })}`, importing.file);
      toast.success(`Imported ${result.lines} lines (${result.duplicates} already imported)`);
      setImporting(null); refresh();
    } catch (e) { toast.error(e); }
  }
  const columnOptions = (importing?.preview?.header ?? []).map((h: string, i: number) => ({ value: i, label: `${i + 1}: ${h}` }));
  return (
    <div>
      <PageHeader title="Bank statements" subtitle="Import your bank's CSV, OFX or QIF download, then match each line to what is in the books or book it with a rule."
        actions={<>
          <BankPicker className="input w-64" value={bank} onChange={setBank} />
          {can("banking:reconcile") && <button className="btn-secondary" onClick={async () => { const r = await api.post(`/banking/statements/auto-match?bank_account_id=${bank}`); toast.success(`${r.matched} matched`); refresh(); }}>Auto-match</button>}
          {can("banking:post") && <button className="btn-secondary" onClick={async () => { try { const r = await api.post(`/banking/statements/apply-rules?bank_account_id=${bank}`); toast.success(`${r.booked} booked by rules`); refresh(); } catch (e) { toast.error(e); } }}>Apply bank rules</button>}
          {can("banking:write") && <><input ref={fileInput} type="file" className="hidden" accept=".csv,.ofx,.qfx,.qif,.txt" onChange={(e) => chooseFile(e.target.files?.[0])} />
            <button className="btn-primary" onClick={() => fileInput.current?.click()}>Import statement</button></>}
        </>} />
      <div className="mb-3"><Select className="input w-48" value={status} onChange={setStatus} placeholder="All lines"
        options={[{ value: "UNMATCHED", label: "Unmatched" }, { value: "MATCHED", label: "Matched" }, { value: "IGNORED", label: "Ignored" }]} /></div>
      <Card bodyClass="">{lines.isLoading ? <Spinner /> : <DataTable rows={lines.data ?? []} empty="No statement lines. Import a statement from your online banking." columns={[
        { key: "line_date", label: "Date", type: "date" }, { key: "description", label: "Description" }, { key: "reference", label: "Reference" },
        { key: "amount", label: "Amount", className: "num", render: (r) => <Money value={r.amount} /> },
        { key: "status", label: "Status", type: "badge" },
        { key: "suggestion", label: "Suggestion", sortable: false, render: (r) => r.suggestion?.type === "match"
          ? <span className="text-xs">Matches {r.suggestion.reference ?? ""} {r.suggestion.description} ({fmtDate(r.suggestion.date)})</span>
          : r.suggestion?.type === "rule" ? <span className="text-xs">Rule: {r.suggestion.rule}</span> : null },
        { key: "_a", label: "", sortable: false, render: (r) => <div className="flex justify-end gap-1">
          {r.status === "UNMATCHED" && can("banking:reconcile") && <button className="btn-secondary btn-sm" onClick={async () => {
            setMatch({ line: r, candidates: await api.get(`/banking/statements/lines/${r.id}/candidates`) }); }}>Match</button>}
          {r.status === "UNMATCHED" && can("banking:post") && <button className="btn-secondary btn-sm" onClick={() => setBook({ line: r,
            account_id: r.suggestion?.account_id ?? null, tax_code_id: r.suggestion?.tax_code_id ?? null, description: r.description })}>Book</button>}
          {r.status === "UNMATCHED" && can("banking:reconcile") && <button className="btn-ghost btn-sm" onClick={async () => { await api.post(`/banking/statements/lines/${r.id}/ignore`); refresh(); }}>Ignore</button>}
          {r.status === "MATCHED" && can("banking:reconcile") && <button className="btn-ghost btn-sm" onClick={async () => { try { await api.post(`/banking/statements/lines/${r.id}/unmatch`); refresh(); } catch (e) { toast.error(e); } }}>Unmatch</button>}
          {r.status === "IGNORED" && <button className="btn-ghost btn-sm" onClick={async () => { await api.post(`/banking/statements/lines/${r.id}/ignore?restore=true`); refresh(); }}>Restore</button>}
        </div> },
      ]} />}</Card>
      <Modal title={`Import ${importing?.file.name ?? ""}`} open={!!importing} onClose={() => setImporting(null)} wide footer={<>
        <button className="btn-secondary" onClick={() => setImporting(null)}>Cancel</button><button className="btn-primary" onClick={runImport}>Import</button></>}>
        {importing && (importing.format !== "csv" ? <p className="text-sm">{importing.format.toUpperCase()} file: transactions are read with their bank IDs, so importing the same file twice is safe.</p> : (
          <div className="space-y-3 text-sm">
            <Notice>Columns were detected from the header row. Adjust them if the preview looks wrong. Duplicates are skipped automatically.</Notice>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              {["date", "description", "amount", "debit", "credit", "balance", "reference"].map((key) => (
                <Field key={key} label={key.charAt(0).toUpperCase() + key.slice(1)}>
                  <Select value={importing.mapping[key] ?? importing.preview?.columns?.[key] ?? ""} placeholder="(none)" options={columnOptions}
                    onChange={(v) => setImporting({ ...importing, mapping: { ...importing.mapping, [key]: v === "" ? null : Number(v) } })} />
                </Field>))}
              <Field label="Date format (optional)"><input className="input" placeholder="%d/%m/%Y" value={importing.mapping.date_format ?? ""}
                onChange={(e) => setImporting({ ...importing, mapping: { ...importing.mapping, date_format: e.target.value } })} /></Field>
              <div className="flex items-end"><Checkbox checked={!!importing.mapping.invert} onChange={(v) => setImporting({ ...importing, mapping: { ...importing.mapping, invert: v } })}
                label="Flip signs" help="For credit-card exports where purchases are positive" /></div>
            </div>
            <div className="overflow-x-auto"><table className="table text-xs"><thead><tr>{(importing.preview?.header ?? []).map((h: string, i: number) => <th key={i}>{i + 1}: {h}</th>)}</tr></thead>
              <tbody>{(importing.preview?.sample ?? []).map((row: string[], i: number) => <tr key={i}>{row.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody></table></div>
          </div>
        ))}
      </Modal>
      <Modal title="Book statement line" open={!!book} onClose={() => setBook(null)} footer={<>
        <button className="btn-secondary" onClick={() => setBook(null)}>Cancel</button>
        <button className="btn-primary" onClick={async () => {
          try { await api.post(`/banking/statements/lines/${book.line.id}/book`, { account_id: book.account_id, tax_code_id: book.tax_code_id,
            description: book.description, cost_centre_id: book.cost_centre_id ?? null }); toast.success("Booked and matched"); setBook(null); refresh(); }
          catch (e) { toast.error(e); } }}>Book</button></>}>
        {book && <div className="space-y-3 text-sm">
          <p>{fmtDate(book.line.line_date)} · {book.line.description} · <Money value={book.line.amount} /></p>
          <Field label="Account"><AccountPicker value={book.account_id} filter={(a) => !["BANK", "CREDIT_CARD", "RECEIVABLE", "PAYABLE"].includes(a.sub_type)} onChange={(v) => setBook({ ...book, account_id: v })} /></Field>
          <Field label="VAT code"><TaxCodePicker value={book.tax_code_id} onChange={(v) => setBook({ ...book, tax_code_id: v })} /></Field>
          <Field label="Description"><input className="input" value={book.description} onChange={(e) => setBook({ ...book, description: e.target.value })} /></Field>
          <p className="text-xs text-slate-500">This creates and posts a cashbook entry. Customer receipts and supplier payments should be captured under Sales/Purchases (so they settle invoices) and then matched.</p>
        </div>}
      </Modal>
      <Modal title="Match to the books" open={!!match} onClose={() => setMatch(null)} footer={<button className="btn-secondary" onClick={() => setMatch(null)}>Close</button>}>
        {match && (match.candidates.length === 0 ? <Notice kind="warning">Nothing in the books with this amount within 31 days. Capture the receipt or payment first, or book the line.</Notice> : (
          <table className="table"><tbody>{match.candidates.map((c: any) => (
            <tr key={c.gl_line_id}><td>{fmtDate(c.date)}</td><td>{c.reference}</td><td>{c.description}</td><td className="num"><Money value={c.amount} /></td>
              <td><button className="btn-primary btn-sm" onClick={async () => { try { await api.post(`/banking/statements/lines/${match.line.id}/match`, { gl_line_id: c.gl_line_id }); setMatch(null); refresh(); } catch (e) { toast.error(e); } }}>Match</button></td></tr>
          ))}</tbody></table>
        ))}
      </Modal>
    </div>
  );
}

export function RulesPage() {
  return (
    <ResourcePage<any> title="Bank rules" subtitle="When a statement line's description contains the text, book it to this account with this VAT code. Lower priority numbers are tried first."
      queryKey={["bank-rules"]} list={() => api.get("/banking/rules")}
      columns={[{ key: "priority", label: "Priority", type: "number", render: (r) => r.priority }, { key: "name", label: "Name" },
        { key: "match_text", label: "Description contains" }, { key: "direction", label: "Direction" }, { key: "payee", label: "Payee" },
        { key: "is_active", label: "Active", type: "bool" }]}
      fields={[
        { name: "name", label: "Rule name" }, { name: "match_text", label: "Description contains" },
        { name: "direction", label: "Money", type: "select", options: [{ value: "ANY", label: "In or out" }, { value: "IN", label: "In only" }, { value: "OUT", label: "Out only" }] },
        { name: "bank_account_id", label: "Bank account (blank = all)", type: "bank" },
        { name: "account_id", label: "Book to account", type: "account" }, { name: "tax_code_id", label: "VAT code", type: "taxcode" },
        { name: "payee", label: "Payee name" }, { name: "priority", label: "Priority", type: "number" }, { name: "is_active", label: "Active", type: "checkbox" },
      ]}
      defaults={{ direction: "OUT", priority: 100, is_active: true }}
      create={(p) => api.post("/banking/rules", p)} update={(r, p) => api.put(`/banking/rules/${r.id}`, p)} remove={(r) => api.del(`/banking/rules/${r.id}`)}
      writePermission="banking:write" />
  );
}

// ------------------------------------------------------------------ reconciliation

export function ReconcilePage() {
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { data: banks = [] } = useBanks();
  const [bank, setBank] = useState<number | null>(null);
  useEffect(() => { if (!bank && banks.length) setBank(banks[0].id); }, [banks, bank]);
  const history = useQuery({ queryKey: ["recs", bank], enabled: !!bank, queryFn: () => api.get<any[]>(`/banking/reconciliations?bank_account_id=${bank}`) });
  const current = history.data?.find((r) => r.status === "IN_PROGRESS");
  const rec = useQuery({ queryKey: ["rec", current?.id], enabled: !!current, queryFn: () => api.get<any>(`/banking/reconciliations/${current.id}`) });
  const [start, setStart] = useState({ statement_date: today(), statement_balance: "" });
  const [showTicked, setShowTicked] = useState(true);
  const refresh = () => { queryClient.invalidateQueries({ queryKey: ["recs"] }); queryClient.invalidateQueries({ queryKey: ["rec"] }); };
  async function toggle(ids: number[], ticked: boolean) {
    try { await api.post(`/banking/reconciliations/${current.id}/toggle`, { gl_line_ids: ids, ticked }); refresh(); } catch (e) { toast.error(e); }
  }
  const lines = useMemo(() => (rec.data?.lines ?? []).filter((l: any) => showTicked || !l.ticked), [rec.data, showTicked]);
  return (
    <div className="space-y-4">
      <PageHeader title="Bank reconciliation" subtitle="Tick the ledger entries that appear on the bank statement until the difference is nil, then complete."
        actions={<BankPicker className="input w-64" value={bank} onChange={setBank} />} />
      {!current && can("banking:reconcile") && (
        <Card title="Start a reconciliation">
          <div className="flex flex-wrap items-end gap-3">
            <Field label="Statement date"><input type="date" className="input" value={start.statement_date} onChange={(e) => setStart({ ...start, statement_date: e.target.value })} /></Field>
            <Field label="Closing balance on the statement (R)"><input className="input text-right" value={start.statement_balance} onChange={(e) => setStart({ ...start, statement_balance: e.target.value })} /></Field>
            <button className="btn-primary" onClick={async () => { try { await api.post("/banking/reconciliations", { bank_account_id: bank, ...start }); refresh(); } catch (e) { toast.error(e); } }}>Start</button>
          </div>
          <p className="mt-2 text-xs text-slate-500">Credit card accounts: enter the balance owed as a negative number.</p>
        </Card>
      )}
      {current && rec.data && (
        <>
          <div className="grid gap-3 md:grid-cols-5">
            <Card><div className="label">Statement date</div><div className="text-lg font-semibold">{fmtDate(rec.data.statement_date)}</div></Card>
            <Card><div className="label">Opening (last reconciled)</div><div className="text-lg"><Money value={rec.data.opening_balance} /></div></Card>
            <Card><div className="label">Ticked items</div><div className="text-lg"><Money value={rec.data.ticked_total} /></div></Card>
            <Card><div className="label">Statement balance</div><div className="text-lg"><Money value={rec.data.statement_balance} /></div></Card>
            <Card><div className="label">Difference</div><div className={`text-lg font-semibold ${toNumber(rec.data.difference) === 0 ? "text-green-700" : "text-red-700"}`}><Money value={rec.data.difference} /></div></Card>
          </div>
          <Card title="Ledger entries up to the statement date" bodyClass="" actions={<>
            <Checkbox checked={showTicked} onChange={setShowTicked} label="Show ticked" />
            <button className="btn-secondary btn-sm" onClick={() => toggle(rec.data.lines.filter((l: any) => !l.ticked).map((l: any) => l.gl_line_id), true)}>Tick all</button>
            <button className="btn-secondary btn-sm" onClick={() => downloadFile(`/banking/reconciliations/${current.id}?format=csv`)}>CSV</button>
            <ConfirmButton label="Discard" className="btn-secondary btn-sm" title="Discard this reconciliation?" message="Ticks are removed; nothing in the ledger changes."
              onConfirm={async () => { await api.del(`/banking/reconciliations/${current.id}`); refresh(); }} />
            <button className="btn-primary btn-sm" disabled={toNumber(rec.data.difference) !== 0} onClick={async () => {
              try { await api.post(`/banking/reconciliations/${current.id}/complete`); toast.success("Reconciliation completed"); refresh(); } catch (e) { toast.error(e); } }}>Complete</button>
          </>}>
            <DataTable rows={lines} rowKey={(l) => l.gl_line_id} empty="No unreconciled entries." columns={[
              { key: "ticked", label: "", sortable: false, render: (l) => <input type="checkbox" className="h-4 w-4" checked={l.ticked} onChange={(e) => toggle([l.gl_line_id], e.target.checked)} /> },
              { key: "date", label: "Date", type: "date" }, { key: "reference", label: "Reference" }, { key: "description", label: "Description" },
              { key: "deposit", label: "Money in", className: "num", render: (l) => toNumber(l.amount) > 0 ? fmtMoney(l.amount) : "" },
              { key: "withdrawal", label: "Money out", className: "num", render: (l) => toNumber(l.amount) < 0 ? fmtMoney(-toNumber(l.amount)) : "" },
              { key: "matched", label: "Statement", render: (l) => l.matched ? <Badge value="MATCHED" /> : null },
            ]} />
            <div className="flex flex-wrap gap-6 border-t border-slate-100 p-3 text-xs text-slate-600">
              <span>Ledger balance at {fmtDate(rec.data.statement_date)}: <b>{fmtMoney(rec.data.ledger_balance)}</b></span>
              <span>Outstanding deposits: <b>{fmtMoney(rec.data.outstanding_deposits)}</b></span>
              <span>Outstanding payments: <b>{fmtMoney(rec.data.outstanding_payments)}</b></span>
              <span>Total of open items: <b>{fmtMoney(fromCents(cents(rec.data.ledger_balance) - cents(rec.data.statement_balance)))}</b></span>
            </div>
          </Card>
        </>
      )}
      <Card title="Completed reconciliations" bodyClass="">
        <DataTable rows={(history.data ?? []).filter((r) => r.status === "COMPLETED")} empty="None yet." columns={[
          { key: "statement_date", label: "Statement date", type: "date" }, { key: "statement_balance", label: "Balance", type: "money" },
          { key: "completed_at", label: "Completed", render: (r) => fmtDate(r.completed_at) },
          { key: "_csv", label: "", sortable: false, render: (r) => <button className="btn-ghost btn-sm" onClick={() => downloadFile(`/banking/reconciliations/${r.id}?format=csv`)}>CSV</button> },
        ]} />
      </Card>
    </div>
  );
}
