import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, downloadFile, openFile, qs } from "../lib/api";
import { useAuth } from "../lib/auth";
import { cents, fmtDate, fmtMoney, fromCents, today, titleCase, toNumber } from "../lib/format";
import { useCustomers, useItems, useSuppliers, useTaxCodes, type Party } from "../lib/lookups";
import { Attachments } from "../components/Attachments";
import { DataTable } from "../components/DataTable";
import { AccountPicker, CostCentrePicker, ItemPicker, PartyPicker, TaxCodePicker, useAccountName } from "../components/pickers";
import { Badge, Card, Checkbox, ConfirmButton, DateRange, Field, Modal, Money, Notice, PageHeader, Select, Spinner,
  useToast } from "../components/ui";

type Module = "sales" | "purchases";
export const DOC_LABELS: Record<string, string> = {
  QUOTE: "Quotation", INVOICE: "Tax invoice", CREDIT_NOTE: "Credit note", WRITE_OFF: "Bad debt write-off",
  PURCHASE_ORDER: "Purchase order", SUPPLIER_INVOICE: "Supplier invoice", SUPPLIER_CREDIT_NOTE: "Supplier credit note",
};
const PLURAL: Record<string, string> = {
  QUOTE: "Quotations", INVOICE: "Tax invoices", CREDIT_NOTE: "Credit notes", WRITE_OFF: "Bad debt write-offs",
  PURCHASE_ORDER: "Purchase orders", SUPPLIER_INVOICE: "Supplier invoices", SUPPLIER_CREDIT_NOTE: "Supplier credit notes",
};
const HELP: Record<string, string> = {
  QUOTE: "Quotes are not posted to the ledger. Convert an accepted quote into a tax invoice.",
  INVOICE: "Posting gives the invoice its sequential number, posts it to the ledger and locks it. Fix mistakes with a credit note.",
  CREDIT_NOTE: "Credit notes reduce what a customer owes and must state the reason (VAT Act s21).",
  WRITE_OFF: "Irrecoverable debts written off; the VAT is claimed back in VAT201 field 17.",
  PURCHASE_ORDER: "Orders to suppliers. Convert to a supplier invoice when the tax invoice arrives.",
  SUPPLIER_INVOICE: "Capture each supplier tax invoice with its own number. Attach the PDF: you need it to claim the VAT.",
  SUPPLIER_CREDIT_NOTE: "Credit notes received from suppliers.",
};

export function DocumentList({ module, docType }: { module: Module; docType: string }) {
  const navigate = useNavigate();
  const { can } = useAuth();
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [unpaid, setUnpaid] = useState(false);
  const [range, setRange] = useState({ from: "", to: "" });
  const params = { doc_type: docType, status, q, unpaid: unpaid || undefined, date_from: range.from, date_to: range.to, limit: 500 };
  const { data, isLoading } = useQuery({ queryKey: ["documents", module, params],
    queryFn: () => api.get<{ items: any[]; total: number }>(`/${module}/documents${qs(params)}`) });
  const payable = docType === "INVOICE" || docType === "SUPPLIER_INVOICE";
  const statuses = docType === "QUOTE" ? ["DRAFT", "SENT", "ACCEPTED", "DECLINED", "CONVERTED"]
    : docType === "PURCHASE_ORDER" ? ["DRAFT", "SENT", "CANCELLED", "CONVERTED"] : ["DRAFT", "POSTED"];
  return (
    <div>
      <PageHeader title={PLURAL[docType]} subtitle={HELP[docType]} actions={<>
        <button className="btn-secondary" onClick={() => downloadFile(`/${module}/documents${qs({ ...params, format: "csv" })}`)}>CSV</button>
        {can(`${module}:write`) && docType !== "WRITE_OFF" &&
          <Link className="btn-primary" to={`/${module}/documents/new?type=${docType}`}>New {DOC_LABELS[docType].toLowerCase()}</Link>}
      </>} />
      <div className="no-print mb-3 flex flex-wrap items-center gap-2">
        <input className="input w-56" placeholder="Number, reference or name" value={q} onChange={(e) => setQ(e.target.value)} />
        <Select className="input w-40" value={status} onChange={setStatus} placeholder="Any status"
          options={statuses.map((s) => ({ value: s, label: titleCase(s) }))} />
        <DateRange from={range.from} to={range.to} onChange={(from, to) => setRange({ from, to })} />
        {payable && <Checkbox checked={unpaid} onChange={setUnpaid} label="Unpaid only" />}
      </div>
      <Card bodyClass="">
        {isLoading ? <Spinner /> : <DataTable rows={data?.items ?? []} onRowClick={(r) => navigate(`/${module}/documents/${r.id}`)}
          columns={[
            { key: "number", label: "Number", render: (r) => r.number ?? <span className="text-slate-500">draft</span> },
            { key: "doc_date", label: "Date", type: "date" },
            ...(payable ? [{ key: "due_date", label: "Due", type: "date" as const }] : []),
            { key: "party_name", label: module === "sales" ? "Customer" : "Supplier" },
            { key: "reference", label: "Reference" },
            { key: "total", label: "Total", type: "money", currency: (r) => r.currency_code },
            ...(payable ? [{ key: "outstanding", label: "Outstanding", type: "money" as const, currency: (r: any) => r.currency_code }] : []),
            { key: "status", label: "Status", render: (r) => <span className="flex gap-1"><Badge value={r.status} />
              {r.payment_status && r.payment_status !== "PAID" && <Badge value={r.payment_status} />}</span> },
          ]} />}
      </Card>
      {data && data.total > data.items.length && <p className="mt-2 text-xs text-slate-500">Showing {data.items.length} of {data.total}; narrow the filters to see others.</p>}
    </div>
  );
}

type Line = { item_id: number | null; description: string; quantity: string; unit_price: string; discount_percent: string;
  tax_code_id: number | null; account_id: number | null; cost_centre_id: number | null };

const emptyLine = (taxCode: number | null = null, account: number | null = null): Line => ({
  item_id: null, description: "", quantity: "1", unit_price: "", discount_percent: "0", tax_code_id: taxCode,
  account_id: account, cost_centre_id: null });

export function DocumentPage() {
  const { module = "sales", id = "new" } = useParams();
  const [search] = useSearchParams();
  const docQuery = useQuery({ queryKey: ["document", module, id], enabled: id !== "new",
    queryFn: () => api.get<any>(`/${module}/documents/${id}`) });
  if (id !== "new" && (docQuery.isLoading || !docQuery.data)) return <Spinner />;
  const doc = docQuery.data;
  const quoteLike = doc && ["QUOTE", "PURCHASE_ORDER"].includes(doc.doc_type);
  const showEditor = !doc || (!quoteLike && doc.status === "DRAFT") || (quoteLike && search.get("edit") === "1" && doc.status !== "CONVERTED");
  if (!showEditor) return <DocumentView module={module as Module} doc={doc} />;
  return <DocumentEditor module={module as Module} doc={doc} docType={doc?.doc_type ?? search.get("type") ?? "INVOICE"}
    partyId={search.get("party")} relatedId={search.get("related")} />;
}

function DocumentEditor({ module, doc, docType, partyId, relatedId }: { module: Module; doc?: any; docType: string;
  partyId: string | null; relatedId: string | null }) {
  const navigate = useNavigate();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { can } = useAuth();
  const sales = module === "sales";
  const kind = sales ? "customer" : "supplier";
  const customers = useCustomers();
  const suppliers = useSuppliers();
  const parties = (sales ? customers.data : suppliers.data) ?? [];
  const { data: taxCodes = [] } = useTaxCodes();
  const { data: items = [] } = useItems();
  const [form, setForm] = useState<any>(() => doc ? {
    party_id: doc.customer_id ?? doc.supplier_id, doc_date: doc.doc_date, due_date: doc.due_date ?? "", reference: doc.reference ?? "",
    exchange_rate: doc.currency_code !== "ZAR" ? doc.exchange_rate : "", tax_inclusive: doc.tax_inclusive, notes: doc.notes ?? "",
    terms: doc.terms ?? "", reason: doc.reason ?? "", valid_tax_invoice: doc.valid_tax_invoice, is_opening_balance: doc.is_opening_balance,
    related_document_id: doc.related_document_id,
    lines: doc.lines.map((l: any) => ({ item_id: l.item_id, description: l.description, quantity: l.quantity, unit_price: l.unit_price,
      discount_percent: l.discount_percent, tax_code_id: l.tax_code_id, account_id: l.account_id, cost_centre_id: l.cost_centre_id })),
  } : { party_id: partyId ? Number(partyId) : null, doc_date: today(), due_date: "", reference: "", exchange_rate: "",
    tax_inclusive: false, notes: "", terms: "", reason: "", valid_tax_invoice: true, is_opening_balance: false,
    related_document_id: relatedId ? Number(relatedId) : null, lines: [emptyLine()] });
  const [busy, setBusy] = useState(false);
  const party: Party | undefined = parties.find((p) => p.id === form.party_id);
  const currency = party?.currency_code ?? "ZAR";
  const set = (patch: any) => setForm((f: any) => ({ ...f, ...patch }));
  const setLine = (index: number, patch: Partial<Line>) => setForm((f: any) => ({
    ...f, lines: f.lines.map((l: Line, i: number) => (i === index ? { ...l, ...patch } : l)) }));
  const isCredit = ["CREDIT_NOTE", "SUPPLIER_CREDIT_NOTE"].includes(docType);
  const relatedType = { CREDIT_NOTE: "INVOICE", SUPPLIER_CREDIT_NOTE: "SUPPLIER_INVOICE" }[docType as string];
  const related = useQuery({ queryKey: ["related", module, form.party_id, relatedType], enabled: !!relatedType && !!form.party_id,
    queryFn: () => api.get<{ items: any[] }>(`/${module}/documents${qs({ doc_type: relatedType, party_id: form.party_id, status: "POSTED", limit: 200 })}`) });

  useEffect(() => {
    if (!party || doc) return;
    const defaultTax = party.default_tax_code_id;
    setForm((f: any) => ({ ...f, lines: f.lines.map((l: Line) => ({ ...l,
      tax_code_id: l.tax_code_id ?? defaultTax, account_id: l.account_id ?? (party.default_account_id ?? null) })) }));
    if (party.currency_code !== "ZAR") {
      api.get<{ rate: string | null }>(`/exchange-rates/lookup${qs({ currency_code: party.currency_code, on: form.doc_date })}`)
        .then((r) => r.rate && setForm((f: any) => ({ ...f, exchange_rate: f.exchange_rate || r.rate })));
    }
  }, [party?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const totals = useMemo(() => {
    let excl = 0, vat = 0, incl = 0;
    const perLine = form.lines.map((l: Line) => {
      const code = taxCodes.find((t) => t.id === l.tax_code_id);
      const rate = toNumber(code?.rate);
      const amount = Math.round(toNumber(l.quantity) * toNumber(l.unit_price) * (100 - toNumber(l.discount_percent)));
      let lineExcl: number, lineVat: number;
      if (form.tax_inclusive) { lineVat = Math.round(amount * rate / (100 + rate)); lineExcl = amount - lineVat; }
      else { lineExcl = amount; lineVat = Math.round(amount * rate / 100); }
      excl += lineExcl; vat += lineVat; incl += lineExcl + lineVat;
      return lineExcl + lineVat;
    });
    return { excl: excl / 100, vat: vat / 100, incl: incl / 100, perLine: perLine.map((c: number) => c / 100) };
  }, [form.lines, form.tax_inclusive, taxCodes]);

  function chooseItem(index: number, itemId: number | null) {
    const item = items.find((i) => i.id === itemId);
    if (!item) return setLine(index, { item_id: null });
    setLine(index, { item_id: item.id, description: item.name, unit_price: String(Number(sales ? item.sales_price : item.purchase_price)),
      account_id: sales ? item.income_account_id : item.expense_account_id,
      tax_code_id: (sales ? item.sales_tax_code_id : item.purchase_tax_code_id) ?? party?.default_tax_code_id ?? null });
  }

  async function save(post: boolean) {
    setBusy(true);
    try {
      const body = { ...form, doc_type: docType, due_date: form.due_date || null, exchange_rate: currency === "ZAR" ? null : form.exchange_rate || null,
        reference: form.reference || null, notes: form.notes || null, terms: form.terms || null, reason: form.reason || null,
        lines: form.lines.filter((l: Line) => l.description || l.item_id || toNumber(l.unit_price)).map((l: Line) => ({
          ...l, quantity: String(l.quantity || "0"), unit_price: String(l.unit_price || "0"), discount_percent: String(l.discount_percent || "0") })) };
      let saved = doc ? await api.put(`/${module}/documents/${doc.id}`, body) : await api.post(`/${module}/documents`, body);
      if (post) saved = await api.post(`/${module}/documents/${saved.id}/post`);
      toast.success(post ? `${DOC_LABELS[docType]} ${saved.number} posted` : "Draft saved");
      queryClient.invalidateQueries({ queryKey: ["documents"] });
      queryClient.invalidateQueries({ queryKey: ["document", module, String(saved.id)] });
      navigate(`/${module}/documents/${saved.id}`, { replace: true });
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  }

  const postable = !["QUOTE", "PURCHASE_ORDER"].includes(docType);
  const direction = sales ? "OUTPUT" : "INPUT";
  return (
    <div className="space-y-4">
      <PageHeader title={`${doc ? "Edit" : "New"} ${DOC_LABELS[docType].toLowerCase()}${doc?.number ? " " + doc.number : ""}`}
        subtitle={HELP[docType]} actions={<>
          {doc && <ConfirmButton label="Delete draft" className="btn-danger" title="Delete this draft?" message="The draft is removed. Posted documents can never be deleted."
            onConfirm={async () => { await api.del(`/${module}/documents/${doc.id}`); queryClient.invalidateQueries({ queryKey: ["documents"] }); navigate(-1); }} />}
          {doc && <button className="btn-secondary" onClick={() => openFile(`/${module}/documents/${doc.id}/pdf`)}>Preview PDF</button>}
          <button className="btn-secondary" disabled={busy} onClick={() => save(false)}>Save draft</button>
          {postable && can(`${module}:post`) && <button className="btn-primary" disabled={busy} onClick={() => save(true)}>Save and post</button>}
          {!postable && <button className="btn-primary" disabled={busy} onClick={() => save(false)}>Save</button>}
        </>} />
      <Card>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <Field label={sales ? "Customer" : "Supplier"} className="md:col-span-2">
            <PartyPicker kind={kind} value={form.party_id} onChange={(v) => set({ party_id: v })} disabled={!!doc} />
          </Field>
          <Field label="Date"><input type="date" className="input" value={form.doc_date} onChange={(e) => set({ doc_date: e.target.value })} /></Field>
          <Field label={docType === "QUOTE" ? "Valid until" : "Due date"} help={!form.due_date && party ? `Default: ${party.payment_terms_days} days` : undefined}>
            <input type="date" className="input" value={form.due_date} onChange={(e) => set({ due_date: e.target.value })} /></Field>
          <Field label={sales ? "Customer's order / reference" : "Supplier's invoice number"}>
            <input className="input" value={form.reference} onChange={(e) => set({ reference: e.target.value })} /></Field>
          {currency !== "ZAR" && <Field label={`Exchange rate (R per 1 ${currency})`}>
            <input className="input text-right" value={form.exchange_rate} onChange={(e) => set({ exchange_rate: e.target.value })} /></Field>}
          {relatedType && <Field label="Original invoice" className="md:col-span-2">
            <Select value={form.related_document_id} placeholder="(not linked)" onChange={(v) => set({ related_document_id: v ? Number(v) : null })}
              options={(related.data?.items ?? []).map((d) => ({ value: d.id, label: `${d.number} - ${fmtDate(d.doc_date)} - ${fmtMoney(d.total, d.currency_code)}` }))} />
          </Field>}
          {(isCredit || docType === "WRITE_OFF") && <Field label="Reason for the credit (printed)" className="md:col-span-2">
            <input className="input" value={form.reason} onChange={(e) => set({ reason: e.target.value })} /></Field>}
          <div className="flex flex-col justify-end gap-2 md:col-span-2">
            <Checkbox checked={form.tax_inclusive} onChange={(v) => set({ tax_inclusive: v })} label="Prices include VAT" />
            {!sales && <Checkbox checked={form.valid_tax_invoice} onChange={(v) => set({ valid_tax_invoice: v })}
              label="I hold a valid tax invoice" help="Input VAT may only be claimed with a valid tax invoice (VAT Act s16(2))" />}
            {["INVOICE", "SUPPLIER_INVOICE", "CREDIT_NOTE", "SUPPLIER_CREDIT_NOTE"].includes(docType) && !doc?.number &&
              <Checkbox checked={form.is_opening_balance} onChange={(v) => set({ is_opening_balance: v })} label="Opening balance (take-on)"
                help="Posts to the opening balance suspense account, with no VAT or income" />}
          </div>
        </div>
      </Card>
      <Card title="Lines" bodyClass="overflow-x-auto">
        <table className="table min-w-[1000px]">
          <thead><tr><th className="w-44">Item</th><th className="min-w-[14rem]">Description</th><th className="w-20 text-right">Qty</th>
            <th className="w-28 text-right">Unit price</th><th className="w-16 text-right">Disc %</th><th className="w-48">VAT code</th>
            <th className="w-52">Account</th><th className="w-28 text-right">Total</th><th className="w-8" /></tr></thead>
          <tbody>{form.lines.map((line: Line, index: number) => (
            <tr key={index}>
              <td><ItemPicker className="input-sm" value={line.item_id} onChange={(v) => chooseItem(index, v)} /></td>
              <td><input className="input-sm" value={line.description} onChange={(e) => setLine(index, { description: e.target.value })} />
                <div className="mt-1"><CostCentrePicker className="input-sm" value={line.cost_centre_id} onChange={(v) => setLine(index, { cost_centre_id: v })} /></div></td>
              <td><input className="input-sm text-right" value={line.quantity} onChange={(e) => setLine(index, { quantity: e.target.value })} /></td>
              <td><input className="input-sm text-right" value={line.unit_price} onChange={(e) => setLine(index, { unit_price: e.target.value })} /></td>
              <td><input className="input-sm text-right" value={line.discount_percent} onChange={(e) => setLine(index, { discount_percent: e.target.value })} /></td>
              <td><TaxCodePicker className="input-sm" direction={direction} value={line.tax_code_id} onChange={(v) => setLine(index, { tax_code_id: v })} /></td>
              <td>{!form.is_opening_balance && docType !== "WRITE_OFF" && <AccountPicker className="input-sm" value={line.account_id}
                onChange={(v) => setLine(index, { account_id: v })}
                filter={(a) => sales ? a.account_type === "INCOME" : !["BANK", "CREDIT_CARD", "RECEIVABLE", "PAYABLE", "VAT"].includes(a.sub_type)} />}</td>
              <td className="num">{fmtMoney(totals.perLine[index], currency)}</td>
              <td><button className="btn-ghost btn-sm" title="Remove line" onClick={() => set({ lines: form.lines.filter((_: Line, i: number) => i !== index) })}>x</button></td>
            </tr>
          ))}</tbody>
        </table>
        <div className="flex flex-wrap items-start justify-between gap-4 p-3">
          <button className="btn-secondary btn-sm" onClick={() => set({ lines: [...form.lines, emptyLine(party?.default_tax_code_id ?? null, party?.default_account_id ?? null)] })}>Add line</button>
          <table className="text-sm">
            <tbody>
              <tr><td className="pr-6 text-slate-500">Total excluding VAT</td><td className="num">{fmtMoney(totals.excl, currency)}</td></tr>
              <tr><td className="pr-6 text-slate-500">VAT</td><td className="num">{fmtMoney(totals.vat, currency)}</td></tr>
              <tr className="font-semibold"><td className="pr-6">Total</td><td className="num">{fmtMoney(totals.incl, currency)}</td></tr>
              {currency !== "ZAR" && toNumber(form.exchange_rate) > 0 && <tr className="text-xs text-slate-500"><td className="pr-6">In rand</td>
                <td className="num">{fmtMoney(fromCents(cents(totals.incl * toNumber(form.exchange_rate))))}</td></tr>}
            </tbody>
          </table>
        </div>
      </Card>
      <Card>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <Field label="Notes (printed)"><textarea className="input min-h-[60px]" value={form.notes} onChange={(e) => set({ notes: e.target.value })} /></Field>
          {sales && <Field label="Terms (printed; defaults from company settings)"><textarea className="input min-h-[60px]" value={form.terms} onChange={(e) => set({ terms: e.target.value })} /></Field>}
        </div>
      </Card>
    </div>
  );
}

function DocumentView({ module, doc }: { module: Module; doc: any }) {
  const navigate = useNavigate();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { can } = useAuth();
  const accountName = useAccountName();
  const { data: taxCodes = [] } = useTaxCodes();
  const [emailOpen, setEmailOpen] = useState(false);
  const [email, setEmail] = useState({ to: "", subject: "", message: "" });
  const [writeOff, setWriteOff] = useState(false);
  const [reason, setReason] = useState("");
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["document", module, String(doc.id)] });
  const action = async (path: string, message: string, goTo = true) => {
    try {
      const result = await api.post(`/${module}/documents/${doc.id}/${path}`);
      toast.success(message);
      queryClient.invalidateQueries({ queryKey: ["documents"] });
      if (goTo && result?.id && result.id !== doc.id) navigate(`/${module}/documents/${result.id}`); else refresh();
    } catch (e) { toast.error(e); }
  };
  const isInvoice = doc.doc_type === "INVOICE" || doc.doc_type === "SUPPLIER_INVOICE";
  const payKind = module === "sales" ? "RECEIPT" : "SUPPLIER_PAYMENT";
  return (
    <div className="space-y-4">
      <PageHeader title={`${DOC_LABELS[doc.doc_type]} ${doc.number ?? ""}`}
        subtitle={<span className="flex flex-wrap items-center gap-2"><Badge value={doc.status} />
          {doc.payment_status && <Badge value={doc.payment_status} />}{doc.party_name} · {fmtDate(doc.doc_date)}
          {doc.is_opening_balance && <Badge value="TEMPLATE" label="Opening balance" />}</span>}
        actions={<>
          <button className="btn-secondary" onClick={() => openFile(`/${module}/documents/${doc.id}/pdf`)}>PDF</button>
          {can(`${module}:write`) && <button className="btn-secondary" onClick={() => {
            setEmail({ to: "", subject: "", message: "" }); setEmailOpen(true); }}>Email</button>}
          {can(`${module}:write`) && ["QUOTE", "PURCHASE_ORDER"].includes(doc.doc_type) && doc.status !== "CONVERTED" &&
            <Link className="btn-secondary" to="?edit=1">Edit</Link>}
          {can(`${module}:write`) && ["QUOTE", "PURCHASE_ORDER"].includes(doc.doc_type) && doc.status !== "CONVERTED" &&
            <button className="btn-primary" onClick={() => action("convert", "Converted to a draft")}>
              Convert to {doc.doc_type === "QUOTE" ? "invoice" : "supplier invoice"}</button>}
          {can(`${module}:write`) && doc.doc_type === "QUOTE" && ["DRAFT", "SENT"].includes(doc.status) && <>
            <button className="btn-secondary" onClick={async () => { await api.post(`/${module}/documents/${doc.id}/status`, { status: "ACCEPTED" }); refresh(); }}>Mark accepted</button>
            <button className="btn-secondary" onClick={async () => { await api.post(`/${module}/documents/${doc.id}/status`, { status: "DECLINED" }); refresh(); }}>Mark declined</button></>}
          {isInvoice && doc.status === "POSTED" && toNumber(doc.outstanding) > 0 && can(`${module}:write`) &&
            <Link className="btn-primary" to={`/${module}/payments/new?kind=${payKind}&party=${doc.customer_id ?? doc.supplier_id}&doc=${doc.id}`}>
              {module === "sales" ? "Receive payment" : "Pay"}</Link>}
          {isInvoice && doc.status === "POSTED" && can(`${module}:write`) &&
            <button className="btn-secondary" onClick={() => action("credit-note", "Draft credit note created")}>Credit note</button>}
          {doc.doc_type === "INVOICE" && doc.status === "POSTED" && toNumber(doc.outstanding) > 0 && can("sales:post") &&
            <button className="btn-secondary" onClick={() => setWriteOff(true)}>Write off</button>}
          {can(`${module}:write`) && doc.doc_type !== "WRITE_OFF" && <button className="btn-secondary" onClick={() => action("duplicate", "Copied to a new draft")}>Copy</button>}
        </>} />
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Details" className="lg:col-span-1">
          <dl className="space-y-2 text-sm">
            <div><dt className="label">{module === "sales" ? "Customer" : "Supplier"}</dt><dd>{doc.party_name}
              {doc.party_vat_number && <span className="block text-xs text-slate-500">VAT {doc.party_vat_number}</span>}
              <span className="block whitespace-pre-line text-xs text-slate-500">{doc.party_address}</span></dd></div>
            <div className="grid grid-cols-2 gap-2">
              <div><dt className="label">Date</dt><dd>{fmtDate(doc.doc_date)}</dd></div>
              <div><dt className="label">Due</dt><dd>{fmtDate(doc.due_date)}</dd></div>
              <div><dt className="label">Reference</dt><dd>{doc.reference || "-"}</dd></div>
              <div><dt className="label">Currency</dt><dd>{doc.currency_code}{doc.currency_code !== "ZAR" && ` @ R${toNumber(doc.exchange_rate).toFixed(4)}`}</dd></div>
            </div>
            {doc.reason && <div><dt className="label">Reason</dt><dd>{doc.reason}</dd></div>}
            {doc.gl_transaction_id && <div><dt className="label">Ledger</dt><dd><Link className="link" to={`/accounting/ledger?txn=${doc.gl_transaction_id}`}>Journal #{doc.gl_transaction_id}</Link></dd></div>}
            {!doc.valid_tax_invoice && <Notice kind="warning">Marked as no valid tax invoice held.</Notice>}
          </dl>
        </Card>
        <Card title="Lines" className="lg:col-span-2" bodyClass="">
          <div className="overflow-x-auto"><table className="table">
            <thead><tr><th>Description</th><th className="text-right">Qty</th><th className="text-right">Price</th><th>VAT</th><th>Account</th>
              <th className="text-right">Excl.</th><th className="text-right">VAT</th><th className="text-right">Total</th></tr></thead>
            <tbody>{doc.lines.map((l: any) => (
              <tr key={l.id}><td>{l.description}</td><td className="num">{toNumber(l.quantity)}</td><td className="num">{fmtMoney(l.unit_price, doc.currency_code)}</td>
                <td>{taxCodes.find((t) => t.id === l.tax_code_id)?.code ?? "-"}</td><td className="text-xs">{accountName(l.account_id)}</td>
                <td className="num">{fmtMoney(l.subtotal, doc.currency_code)}</td><td className="num">{fmtMoney(l.tax_amount, doc.currency_code)}</td>
                <td className="num">{fmtMoney(l.total, doc.currency_code)}</td></tr>
            ))}</tbody>
            <tfoot className="hidden sm:table-footer-group">
              <tr><td colSpan={5} className="text-right text-slate-500">Totals</td><td className="num">{fmtMoney(doc.subtotal, doc.currency_code)}</td>
                <td className="num">{fmtMoney(doc.tax_total, doc.currency_code)}</td><td className="num font-semibold">{fmtMoney(doc.total, doc.currency_code)}</td></tr>
              {doc.outstanding !== null && doc.outstanding !== undefined && <tr><td colSpan={7} className="text-right text-slate-500">
                {isInvoice ? "Outstanding" : "Unallocated"}</td><td className="num font-semibold"><Money value={doc.outstanding} currency={doc.currency_code} /></td></tr>}
            </tfoot>
          </table></div>
          {/* on a phone the table is wider than the screen, and its totals would be out of sight */}
          <div className="flex justify-end px-4 py-3 sm:hidden">
            <table className="text-sm">
              <tbody>
                <tr><td className="pr-6 text-slate-500">Total excluding VAT</td><td className="num">{fmtMoney(doc.subtotal, doc.currency_code)}</td></tr>
                <tr><td className="pr-6 text-slate-500">VAT</td><td className="num">{fmtMoney(doc.tax_total, doc.currency_code)}</td></tr>
                <tr className="font-semibold"><td className="pr-6">Total</td><td className="num">{fmtMoney(doc.total, doc.currency_code)}</td></tr>
                {doc.outstanding !== null && doc.outstanding !== undefined && <tr><td className="pr-6 text-slate-500">{isInvoice ? "Outstanding" : "Unallocated"}</td>
                  <td className="num"><Money value={doc.outstanding} currency={doc.currency_code} /></td></tr>}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
      {doc.allocations?.length > 0 && <Card title="Allocations" bodyClass="">
        <DataTable rows={doc.allocations} columns={[
          { key: "date", label: "Date", type: "date" }, { key: "other_kind", label: "Type", render: (r) => titleCase(r.other_kind) },
          { key: "other_number", label: "Number", render: (r) => <Link className="link" to={`/${module}/${r.other_type === "document" ? "documents" : "payments"}/${r.other_id}`}>{r.other_number}</Link> },
          { key: "amount", label: "Amount", type: "money", currency: () => doc.currency_code },
          { key: "fx_difference", label: "Exchange difference (R)", type: "money" },
          { key: "_x", label: "", sortable: false, render: (r) => can(`${module}:post`) && <button className="btn-ghost btn-sm" onClick={async () => {
            try { await api.del(`/${module}/allocations/${r.id}`); toast.success("Allocation removed"); refresh(); } catch (e) { toast.error(e); } }}>Remove</button> },
        ]} />
      </Card>}
      {["CREDIT_NOTE", "SUPPLIER_CREDIT_NOTE"].includes(doc.doc_type) && doc.status === "POSTED" && toNumber(doc.outstanding) > 0 && can(`${module}:post`) &&
        <CreditAllocator module={module} doc={doc} onDone={refresh} />}
      <Attachments entityType="document" entityId={doc.id} canWrite={can(`${module}:write`)} locked={doc.status === "POSTED"} />
      <Modal title="Email document" open={emailOpen} onClose={() => setEmailOpen(false)} footer={<>
        <button className="btn-secondary" onClick={() => setEmailOpen(false)}>Cancel</button>
        <button className="btn-primary" onClick={async () => {
          try { await api.post(`/${module}/documents/${doc.id}/email`, { to: email.to, subject: email.subject || null, message: email.message || null });
            toast.success("Sent"); setEmailOpen(false); refresh(); } catch (e) { toast.error(e); }
        }}>Send</button></>}>
        <div className="space-y-3">
          <Field label="To"><input className="input" value={email.to} onChange={(e) => setEmail({ ...email, to: e.target.value })} /></Field>
          <Field label="Subject (optional)"><input className="input" value={email.subject} onChange={(e) => setEmail({ ...email, subject: e.target.value })} /></Field>
          <Field label="Message (optional)"><textarea className="input" value={email.message} onChange={(e) => setEmail({ ...email, message: e.target.value })} /></Field>
        </div>
      </Modal>
      <Modal title="Write off as a bad debt" open={writeOff} onClose={() => setWriteOff(false)} footer={<>
        <button className="btn-secondary" onClick={() => setWriteOff(false)}>Cancel</button>
        <button className="btn-danger" disabled={reason.trim().length < 5} onClick={async () => {
          try { const result = await api.post(`/sales/documents/${doc.id}/write-off`, { write_off_date: today(), reason });
            toast.success(`Written off (${result.number})`); setWriteOff(false); refresh(); } catch (e) { toast.error(e); }
        }}>Write off {fmtMoney(doc.outstanding, doc.currency_code)}</button></>}>
        <div className="space-y-3 text-sm">
          <p>The outstanding amount is moved to Bad debts and the VAT in it is claimed back in VAT201 field 17
            (allowed once the debt is irrecoverable, invoice basis). If the customer pays later, record a cashbook receipt with VAT code BDR.</p>
          <Field label="Reason"><input className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        </div>
      </Modal>
    </div>
  );
}

function CreditAllocator({ module, doc, onDone }: { module: Module; doc: any; onDone: () => void }) {
  const toast = useToast();
  const kind = module === "sales" ? "customer" : "supplier";
  const partyId = doc.customer_id ?? doc.supplier_id;
  const items = useQuery({ queryKey: [kind, String(partyId), "open"], queryFn: () => api.get<any[]>(`/${kind}s/${partyId}/open-items`) });
  const [amounts, setAmounts] = useState<Record<string, string>>({});
  const targets = (items.data ?? []).filter((i) => i.sign === 1);
  return (
    <Card title={`Allocate the unallocated ${fmtMoney(doc.outstanding, doc.currency_code)}`} bodyClass="overflow-x-auto">
      {targets.length === 0 ? <p className="p-4 text-sm text-slate-500">No open invoices for this {kind}.</p> : (
        <table className="table"><thead><tr><th>Invoice</th><th>Date</th><th className="text-right">Outstanding</th><th className="w-36 text-right">Allocate</th></tr></thead>
          <tbody>{targets.map((t) => (
            <tr key={`${t.type}${t.id}`}><td>{t.number}</td><td>{fmtDate(t.date)}</td><td className="num">{fmtMoney(t.outstanding, t.currency_code)}</td>
              <td><input className="input-sm text-right" value={amounts[`${t.type}:${t.id}`] ?? ""} onChange={(e) => setAmounts({ ...amounts, [`${t.type}:${t.id}`]: e.target.value })} /></td></tr>))}</tbody></table>)}
      <div className="flex justify-end p-3"><button className="btn-primary btn-sm" onClick={async () => {
        try {
          for (const [key, value] of Object.entries(amounts).filter(([, v]) => toNumber(v) > 0)) {
            const [type, id] = key.split(":");
            await api.post(`/${module}/allocations`, { source: { type: "document", id: doc.id }, target: { type, id: Number(id) }, amount: value, allocation_date: today() });
          }
          toast.success("Allocated"); setAmounts({}); onDone(); items.refetch();
        } catch (e) { toast.error(e); }
      }}>Allocate</button></div>
    </Card>
  );
}
