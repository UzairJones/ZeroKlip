import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, downloadFile, openFile, qs } from "../lib/api";
import { useAuth } from "../lib/auth";
import { cents, fmtDate, fmtMoney, fromCents, today, titleCase, toNumber } from "../lib/format";
import { useCustomers, useSuppliers } from "../lib/lookups";
import { DataTable } from "../components/DataTable";
import { BankPicker, PartyPicker } from "../components/pickers";
import { Badge, Card, ConfirmButton, DateRange, Field, Money, Notice, PageHeader, Select, Spinner, useToast } from "../components/ui";

type Module = "sales" | "purchases";
const KINDS: Record<Module, { kind: string; label: string }[]> = {
  sales: [{ kind: "RECEIPT", label: "Receipt from customer" }, { kind: "CUSTOMER_REFUND", label: "Refund to customer" }],
  purchases: [{ kind: "SUPPLIER_PAYMENT", label: "Payment to supplier" }, { kind: "SUPPLIER_REFUND", label: "Refund from supplier" }],
};
const SOURCE_KINDS = ["RECEIPT", "SUPPLIER_PAYMENT"];

export function PaymentList({ module }: { module: Module }) {
  const navigate = useNavigate();
  const { can } = useAuth();
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [range, setRange] = useState({ from: "", to: "" });
  const params = { kind, status, q, date_from: range.from, date_to: range.to, limit: 500 };
  const { data, isLoading } = useQuery({ queryKey: ["payments", module, params],
    queryFn: () => api.get<{ items: any[] }>(`/${module}/payments${qs(params)}`) });
  return (
    <div>
      <PageHeader title={module === "sales" ? "Receipts and refunds" : "Supplier payments"}
        subtitle={module === "sales" ? "Money received from customers, allocated to their invoices." : "Money paid to suppliers, allocated to their invoices. Drafts can wait for approval."}
        actions={<>
          <button className="btn-secondary" onClick={() => downloadFile(`/${module}/payments${qs({ ...params, format: "csv" })}`)}>CSV</button>
          {can(`${module}:write`) && KINDS[module].map((k) => (
            <Link key={k.kind} className={k.kind === KINDS[module][0].kind ? "btn-primary" : "btn-secondary"}
              to={`/${module}/payments/new?kind=${k.kind}`}>{k.label}</Link>))}
        </>} />
      <div className="no-print mb-3 flex flex-wrap items-center gap-2">
        <input className="input w-48" placeholder="Number or reference" value={q} onChange={(e) => setQ(e.target.value)} />
        <Select className="input w-48" value={kind} onChange={setKind} placeholder="All types" options={KINDS[module].map((k) => ({ value: k.kind, label: k.label }))} />
        <Select className="input w-36" value={status} onChange={setStatus} placeholder="Any status"
          options={["DRAFT", "POSTED", "REVERSED"].map((s) => ({ value: s, label: titleCase(s) }))} />
        <DateRange from={range.from} to={range.to} onChange={(from, to) => setRange({ from, to })} />
      </div>
      <Card bodyClass="">
        {isLoading ? <Spinner /> : <DataTable rows={data?.items ?? []} onRowClick={(r) => navigate(`/${module}/payments/${r.id}`)} columns={[
          { key: "number", label: "Number", render: (r) => r.number ?? <span className="text-slate-500">draft</span> },
          { key: "pay_date", label: "Date", type: "date" }, { key: "kind", label: "Type", render: (r) => titleCase(r.kind) },
          { key: "party_name", label: module === "sales" ? "Customer" : "Supplier" }, { key: "reference", label: "Reference" },
          { key: "amount", label: "Amount", type: "money", currency: (r) => r.currency_code },
          { key: "unallocated", label: "Unallocated", type: "money", currency: (r) => r.currency_code },
          { key: "status", label: "Status", type: "badge" },
        ]} />}
      </Card>
    </div>
  );
}

export function PaymentPage() {
  const { module = "sales", id = "new" } = useParams();
  const query = useQuery({ queryKey: ["payment", module, id], enabled: id !== "new", queryFn: () => api.get<any>(`/${module}/payments/${id}`) });
  if (id !== "new" && (query.isLoading || !query.data)) return <Spinner />;
  const payment = query.data;
  if (payment && payment.status !== "DRAFT") return <PaymentView module={module as Module} payment={payment} />;
  return <PaymentEditor module={module as Module} payment={payment} />;
}

function OpenItemsAllocator({ module, partyId, sourceKind, amounts, setAmounts }: {
  module: Module; partyId: number | null; sourceKind: boolean; amounts: Record<string, string>; setAmounts: (a: Record<string, string>) => void;
}) {
  const kind = module === "sales" ? "customer" : "supplier";
  const items = useQuery({ queryKey: [kind, String(partyId), "open"], enabled: !!partyId,
    queryFn: () => api.get<any[]>(`/${kind}s/${partyId}/open-items`) });
  // A receipt/payment settles invoices (+1 items); a refund settles credits (-1 items).
  const rows = (items.data ?? []).filter((i) => (sourceKind ? i.sign === 1 : i.sign === -1));
  if (!partyId) return <p className="p-4 text-sm text-slate-500">Choose the {kind} to see open items.</p>;
  if (items.isLoading) return <Spinner />;
  if (!rows.length) return <p className="p-4 text-sm text-slate-500">No open {sourceKind ? "invoices" : "credits"}; the amount stays unallocated (on account).</p>;
  return (
    <table className="table">
      <thead><tr><th>Date</th><th>Type</th><th>Number</th><th>Due</th><th className="text-right">Outstanding</th><th className="w-36 text-right">Allocate</th></tr></thead>
      <tbody>{rows.map((r) => {
        const key = `${r.type}:${r.id}`;
        return (
          <tr key={key}>
            <td>{fmtDate(r.date)}</td><td>{titleCase(r.doc_type)}</td><td>{r.number}</td><td>{fmtDate(r.due_date)}</td>
            <td className="num">{fmtMoney(r.outstanding, r.currency_code)}</td>
            <td><input className="input-sm text-right" value={amounts[key] ?? ""} placeholder="0.00"
              onChange={(e) => setAmounts({ ...amounts, [key]: e.target.value })}
              onDoubleClick={() => setAmounts({ ...amounts, [key]: r.outstanding })} /></td>
          </tr>
        );
      })}</tbody>
    </table>
  );
}

function PaymentEditor({ module, payment }: { module: Module; payment?: any }) {
  const [search] = useSearchParams();
  const navigate = useNavigate();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { can } = useAuth();
  const kind = payment?.kind ?? search.get("kind") ?? KINDS[module][0].kind;
  const customers = useCustomers();
  const suppliers = useSuppliers();
  const parties = (module === "sales" ? customers.data : suppliers.data) ?? [];
  const [form, setForm] = useState<any>(() => payment ? {
    party_id: payment.customer_id ?? payment.supplier_id, bank_account_id: payment.bank_account_id, pay_date: payment.pay_date,
    amount: payment.amount, bank_amount: payment.currency_code === "ZAR" ? "" : payment.bank_amount, reference: payment.reference ?? "",
    method: payment.method, notes: payment.notes ?? "" } : {
    party_id: search.get("party") ? Number(search.get("party")) : null, bank_account_id: null, pay_date: today(), amount: "",
    bank_amount: "", reference: "", method: "EFT", notes: "" });
  const [amounts, setAmounts] = useState<Record<string, string>>(() => Object.fromEntries(
    (payment?.allocation_plan ?? []).map((p: any) => [`${p.type}:${p.id}`, p.amount])));
  const [busy, setBusy] = useState(false);
  const party = parties.find((p) => p.id === form.party_id);
  const currency = party?.currency_code ?? "ZAR";
  const sourceKind = SOURCE_KINDS.includes(kind);
  const docParam = search.get("doc");
  const partyKind = module === "sales" ? "customer" : "supplier";
  const openItems = useQuery({ queryKey: [partyKind, String(form.party_id), "open"], enabled: !!form.party_id,
    queryFn: () => api.get<any[]>(`/${partyKind}s/${form.party_id}/open-items`) });

  useEffect(() => {
    if (!docParam || payment || !openItems.data) return;
    const item = openItems.data.find((i) => i.type === "document" && String(i.id) === docParam);
    if (item) { setAmounts({ [`document:${item.id}`]: item.outstanding }); setForm((f: any) => ({ ...f, amount: f.amount || item.outstanding })); }
  }, [openItems.data]); // eslint-disable-line react-hooks/exhaustive-deps

  const allocated = useMemo(() => Object.values(amounts).reduce((sum, v) => sum + cents(v), 0), [amounts]);
  function autoAllocate() {
    let left = cents(form.amount);
    const next: Record<string, string> = {};
    for (const item of (openItems.data ?? []).filter((i) => (sourceKind ? i.sign === 1 : i.sign === -1))) {
      if (left <= 0) break;
      const take = Math.min(left, cents(item.outstanding));
      next[`${item.type}:${item.id}`] = fromCents(take);
      left -= take;
    }
    setAmounts(next);
  }
  async function save(post: boolean) {
    setBusy(true);
    try {
      const body = { kind, party_id: form.party_id, bank_account_id: form.bank_account_id, pay_date: form.pay_date,
        amount: String(form.amount || "0").replace(/\s/g, ""), bank_amount: currency === "ZAR" ? null : (form.bank_amount || null),
        reference: form.reference || null, method: form.method, notes: form.notes || null, post: false,
        allocations: Object.entries(amounts).filter(([, v]) => toNumber(v) > 0).map(([key, value]) => {
          const [type, itemId] = key.split(":"); return { type, id: Number(itemId), amount: String(value).replace(/\s/g, "") }; }) };
      let saved = payment ? await api.put(`/${module}/payments/${payment.id}`, body) : await api.post(`/${module}/payments`, body);
      if (post) saved = await api.post(`/${module}/payments/${saved.id}/post`);
      toast.success(post ? `${saved.number} posted` : "Draft saved");
      queryClient.invalidateQueries({ queryKey: ["payments"] });
      queryClient.invalidateQueries({ queryKey: [partyKind] });
      navigate(`/${module}/payments/${saved.id}`, { replace: true });
    } catch (e) { toast.error(e); } finally { setBusy(false); }
  }
  return (
    <div className="space-y-4">
      <PageHeader title={KINDS[module].find((k) => k.kind === kind)?.label ?? titleCase(kind)}
        subtitle={payment ? "Draft - post it to update the bank and the account" : undefined}
        actions={<>
          {payment && <ConfirmButton label="Delete draft" className="btn-danger" title="Delete this draft?" message="The draft payment is removed."
            onConfirm={async () => { await api.del(`/${module}/payments/${payment.id}`); navigate(-1); }} />}
          <button className="btn-secondary" disabled={busy} onClick={() => save(false)}>Save draft</button>
          {can(`${module}:post`) && <button className="btn-primary" disabled={busy} onClick={() => save(true)}>Save and post</button>}
        </>} />
      <Card>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <Field label={module === "sales" ? "Customer" : "Supplier"} className="md:col-span-2">
            <PartyPicker kind={partyKind} value={form.party_id} onChange={(v) => { setForm({ ...form, party_id: v }); setAmounts({}); }} /></Field>
          <Field label="Bank account"><BankPicker value={form.bank_account_id} onChange={(v) => setForm({ ...form, bank_account_id: v })} /></Field>
          <Field label="Date"><input type="date" className="input" value={form.pay_date} onChange={(e) => setForm({ ...form, pay_date: e.target.value })} /></Field>
          <Field label={`Amount (${currency})`}><input className="input text-right" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} /></Field>
          {currency !== "ZAR" && <Field label="Rand amount through the bank" help="Exchange differences are posted automatically">
            <input className="input text-right" value={form.bank_amount} onChange={(e) => setForm({ ...form, bank_amount: e.target.value })} /></Field>}
          <Field label="Reference (as on the bank statement)"><input className="input" value={form.reference} onChange={(e) => setForm({ ...form, reference: e.target.value })} /></Field>
          <Field label="Method"><Select value={form.method} onChange={(v) => setForm({ ...form, method: v })}
            options={["EFT", "Debit order", "Card", "Cash", "Cheque", "SWIFT"].map((m) => ({ value: m, label: m }))} /></Field>
          <Field label="Notes" className="md:col-span-4"><input className="input" value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></Field>
        </div>
      </Card>
      <Card title="Allocate to" actions={<button className="btn-secondary btn-sm" onClick={autoAllocate}>Auto-allocate (oldest first)</button>} bodyClass="overflow-x-auto">
        <OpenItemsAllocator module={module} partyId={form.party_id} sourceKind={sourceKind} amounts={amounts} setAmounts={setAmounts} />
        <div className="flex justify-end gap-6 border-t border-slate-100 p-3 text-sm">
          <span>Allocated: <b>{fmtMoney(fromCents(allocated), currency)}</b></span>
          <span>Unallocated: <b className={allocated > cents(form.amount) ? "text-red-700" : ""}>{fmtMoney(fromCents(cents(form.amount) - allocated), currency)}</b></span>
        </div>
      </Card>
    </div>
  );
}

function PaymentView({ module, payment }: { module: Module; payment: any }) {
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const refresh = () => { queryClient.invalidateQueries({ queryKey: ["payment", module, String(payment.id)] }); queryClient.invalidateQueries({ queryKey: ["payments"] }); };
  const [amounts, setAmounts] = useState<Record<string, string>>({});
  const sourceKind = SOURCE_KINDS.includes(payment.kind);
  return (
    <div className="space-y-4">
      <PageHeader title={`${titleCase(payment.kind)} ${payment.number}`} subtitle={<span className="flex items-center gap-2">
        <Badge value={payment.status} />{payment.party_name} · {fmtDate(payment.pay_date)}</span>} actions={<>
        {payment.kind === "SUPPLIER_PAYMENT" && payment.status === "POSTED" &&
          <button className="btn-secondary" onClick={() => openFile(`/purchases/payments/${payment.id}/remittance`)}>Remittance advice</button>}
        {payment.status === "POSTED" && can(`${module}:post`) && <ConfirmButton label="Reverse" className="btn-danger" title="Reverse this payment"
          needReason reasonLabel="Why (e.g. the EFT was returned unpaid)" confirmLabel="Reverse"
          message="Allocations are removed and a mirror entry is posted today. Use this for returned/bounced payments or capture errors."
          onConfirm={async (reason) => { await api.post(`/${module}/payments/${payment.id}/reverse`, { reversal_date: today(), reason }); refresh(); }} />}
      </>} />
      <div className="grid gap-4 md:grid-cols-4">
        <Card><div className="label">Amount</div><div className="kpi"><Money value={payment.amount} currency={payment.currency_code} /></div>
          {payment.currency_code !== "ZAR" && <div className="text-xs text-slate-500">R {payment.bank_amount} through the bank</div>}</Card>
        <Card><div className="label">Unallocated</div><div className="kpi"><Money value={payment.unallocated ?? 0} currency={payment.currency_code} /></div></Card>
        <Card><div className="label">Reference</div><div className="text-sm">{payment.reference || "-"}</div><div className="label mt-2">Method</div><div className="text-sm">{payment.method}</div></Card>
        <Card><div className="label">Ledger</div><div className="text-sm">{payment.gl_transaction_id ? <Link className="link" to={`/accounting/ledger?txn=${payment.gl_transaction_id}`}>Journal #{payment.gl_transaction_id}</Link> : "-"}</div></Card>
      </div>
      <Card title="Allocations" bodyClass="">
        <DataTable rows={payment.allocations} empty="Not allocated yet." columns={[
          { key: "date", label: "Date", type: "date" }, { key: "other_kind", label: "Type", render: (r) => titleCase(r.other_kind) },
          { key: "other_number", label: "Document", render: (r) => <Link className="link" to={`/${module}/${r.other_type === "document" ? "documents" : "payments"}/${r.other_id}`}>{r.other_number}</Link> },
          { key: "amount", label: "Amount", type: "money", currency: () => payment.currency_code },
          { key: "fx_difference", label: "Exchange difference (R)", type: "money" },
          { key: "_x", label: "", sortable: false, render: (r) => can(`${module}:post`) && payment.status === "POSTED" && (
            <button className="btn-ghost btn-sm" onClick={async () => {
              try { await api.del(`/${module}/allocations/${r.id}`); refresh(); } catch (e) { toast.error(e); } }}>Remove</button>) },
        ]} />
      </Card>
      {payment.status === "POSTED" && toNumber(payment.unallocated) > 0 && can(`${module}:post`) && (
        <Card title="Allocate the unallocated amount" bodyClass="">
          <OpenItemsAllocator module={module} partyId={payment.customer_id ?? payment.supplier_id} sourceKind={sourceKind}
            amounts={amounts} setAmounts={setAmounts} />
          <div className="flex justify-end p-3"><button className="btn-primary" onClick={async () => {
            try {
              await api.post(`/${module}/payments/${payment.id}/allocate`, { allocation_date: today(),
                allocations: Object.entries(amounts).filter(([, v]) => toNumber(v) > 0).map(([key, value]) => {
                  const [type, itemId] = key.split(":"); return { type, id: Number(itemId), amount: value }; }) });
              toast.success("Allocated"); setAmounts({}); refresh();
            } catch (e) { toast.error(e); }
          }}>Allocate</button></div>
        </Card>
      )}
      {payment.status === "REVERSED" && <Notice kind="warning">This payment was reversed.</Notice>}
    </div>
  );
}
