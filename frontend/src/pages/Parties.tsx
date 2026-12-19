import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, downloadFile, openFile, qs } from "../lib/api";
import { useAuth } from "../lib/auth";
import { addDays, fmtDate, fmtMoney, today, titleCase } from "../lib/format";
import { useCurrencies } from "../lib/lookups";
import { DataTable } from "../components/DataTable";
import { FormGrid, payloadFrom, ResourcePage, type FieldDef } from "../components/ResourcePage";
import { Card, DateRange, Field, Modal, Money, PageHeader, Spinner, Tabs, useToast } from "../components/ui";

type Kind = "customer" | "supplier";

function partyFields(kind: Kind, currencies: { code: string; name: string }[]): FieldDef[] {
  const common: FieldDef[] = [
    { name: "code", label: "Code", placeholder: "Leave blank to number automatically", readOnlyOnEdit: false },
    { name: "name", label: "Name" },
    { name: "contact_person", label: "Contact person" },
    { name: "email", label: "Email (for invoices and statements)", type: "email" },
    { name: "phone", label: "Phone" },
    { name: "vat_number", label: "VAT number", help: "Required on full tax invoices over R5 000 if they are VAT-registered" },
    { name: "registration_number", label: "Company registration number" },
    { name: "address", label: "Address", type: "textarea" },
    { name: "city", label: "City" },
    { name: "postal_code", label: "Postal code" },
    { name: "country", label: "Country" },
    { name: "currency_code", label: "Currency", type: "select", options: currencies.map((c) => ({ value: c.code, label: `${c.code} - ${c.name}` })),
      help: "Foreign currency accounts are invoiced and settled in that currency" },
    { name: "payment_terms_days", label: "Payment terms (days)", type: "number" },
    { name: "default_tax_code_id", label: "Default VAT code", type: "taxcode", direction: kind === "customer" ? "OUTPUT" : "INPUT" },
  ];
  const specific: FieldDef[] = kind === "customer"
    ? [{ name: "credit_limit", label: "Credit limit (R)", type: "money" }]
    : [{ name: "default_account_id", label: "Default expense account", type: "account" },
       { name: "bank_name", label: "Bank" }, { name: "branch_code", label: "Branch code" },
       { name: "bank_account_number", label: "Bank account number", help: "Stored encrypted; shown masked" },
       { name: "bank_account_type", label: "Account type" }];
  return [...common, ...specific, { name: "is_active", label: "Active", type: "checkbox" },
    { name: "notes", label: "Notes", type: "textarea" }];
}

export function PartyList({ kind }: { kind: Kind }) {
  const navigate = useNavigate();
  const { data: currencies = [] } = useCurrencies();
  const module = kind === "customer" ? "sales" : "purchases";
  const base = kind === "customer" ? "/sales/customers" : "/purchases/suppliers";
  return (
    <ResourcePage<any>
      title={kind === "customer" ? "Customers" : "Suppliers"}
      subtitle={kind === "customer" ? "Debtors: who owes you money. Click a customer for statements and open invoices."
        : "Creditors: who you owe. Click a supplier for statements and open invoices."}
      queryKey={[`${kind}s`, "all"]}
      list={() => api.get(`/${kind}s?include_inactive=true`)}
      search={(r, q) => `${r.code} ${r.name} ${r.email ?? ""}`.toLowerCase().includes(q)}
      columns={[
        { key: "code", label: "Code" }, { key: "name", label: "Name" }, { key: "email", label: "Email" },
        { key: "currency_code", label: "Currency" },
        { key: "balance", label: kind === "customer" ? "Owes us (R)" : "We owe (R)", type: "money" },
        { key: "is_active", label: "Active", type: "bool" },
      ]}
      fields={partyFields(kind, currencies.filter((c) => c.is_active))}
      defaults={{ country: "South Africa", currency_code: "ZAR", payment_terms_days: 30, is_active: true }}
      create={(p) => api.post(`/${kind}s`, p)}
      writePermission={`${module}:write`}
      onRowOpen={(row) => navigate(`${base}/${row.id}`)}
      headerActions={kind === "customer" ? <button className="btn-secondary" onClick={() => downloadFile("/customers-export")}>Export CSV</button> : undefined}
    />
  );
}

export function PartyDetail({ kind }: { kind: Kind }) {
  const { id } = useParams();
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const module = kind === "customer" ? "sales" : "purchases";
  const { data: currencies = [] } = useCurrencies();
  const party = useQuery({ queryKey: [kind, id], queryFn: () => api.get<any>(`/${kind}s/${id}`) });
  const openItems = useQuery({ queryKey: [kind, id, "open"], queryFn: () => api.get<any[]>(`/${kind}s/${id}/open-items`) });
  const [tab, setTab] = useState("open");
  const [range, setRange] = useState({ from: addDays(today(), -90).slice(0, 8) + "01", to: today() });
  const statement = useQuery({ queryKey: [kind, id, "statement", range], enabled: tab === "statement",
    queryFn: () => api.get<any>(`/${kind}s/${id}/statement${qs({ date_from: range.from, date_to: range.to })}`) });
  const [editing, setEditing] = useState(false);
  const [values, setValues] = useState<Record<string, any>>({});
  const [emailOpen, setEmailOpen] = useState(false);
  const [emailTo, setEmailTo] = useState("");
  if (party.isLoading || !party.data) return <Spinner />;
  const p = party.data;
  const fields = partyFields(kind, currencies);
  const docBase = `/${module}/documents`;
  return (
    <div className="space-y-4">
      <PageHeader title={p.name} subtitle={<>{p.code} {p.vat_number && <>· VAT {p.vat_number}</>} · {p.currency_code} ·
        balance <Money value={p.balance} /> {!p.is_active && "· inactive"}</>}
        actions={<>
          {can(`${module}:write`) && !p.anonymized_at && <button className="btn-secondary" onClick={() => {
            setValues({ ...p, bank_account_number: p.bank_account_number }); setEditing(true);
          }}>Edit</button>}
          {can("privacy:write") && <button className="btn-secondary" onClick={() => downloadFile(`/privacy/subjects/${kind}/${p.id}/export`)}>
            POPIA export</button>}
          <Link className="btn-secondary" to={kind === "customer" ? "/sales/customers" : "/purchases/suppliers"}>Back</Link>
        </>} />
      <Tabs active={tab} onChange={setTab} tabs={[{ key: "open", label: "Open items" }, { key: "statement", label: "Statement" },
        { key: "details", label: "Details" }]} />
      {tab === "open" && (
        <Card bodyClass="">
          {openItems.isLoading ? <Spinner /> : <DataTable rows={openItems.data ?? []} rowKey={(r) => `${r.type}${r.id}`}
            onRowClick={(r) => window.location.assign(r.type === "document" ? `${docBase}/${r.id}` : `/${module}/payments/${r.id}`)}
            empty="Nothing outstanding."
            columns={[
              { key: "date", label: "Date", type: "date" }, { key: "doc_type", label: "Type", render: (r) => titleCase(r.doc_type) },
              { key: "number", label: "Number" }, { key: "reference", label: "Reference" },
              { key: "due_date", label: "Due", type: "date" },
              { key: "total", label: "Total", type: "money", currency: (r) => r.currency_code },
              { key: "outstanding", label: "Outstanding", type: "money", currency: (r) => r.currency_code,
                render: (r) => <Money value={Number(r.outstanding) * r.sign} currency={r.currency_code} /> },
            ]} />}
        </Card>
      )}
      {tab === "statement" && (
        <Card title="Statement" actions={<>
          <DateRange from={range.from} to={range.to} onChange={(from, to) => setRange({ from, to })} />
          <button className="btn-secondary btn-sm" onClick={() => openFile(`/${kind}s/${id}/statement${qs({ date_from: range.from, date_to: range.to, format: "pdf" })}`)}>PDF</button>
          <button className="btn-secondary btn-sm" onClick={() => downloadFile(`/${kind}s/${id}/statement${qs({ date_from: range.from, date_to: range.to, format: "csv" })}`)}>CSV</button>
          {can(`${module}:write`) && <button className="btn-secondary btn-sm" onClick={() => { setEmailTo(p.email ?? ""); setEmailOpen(true); }}>Email</button>}
        </>} bodyClass="">
          {statement.isLoading || !statement.data ? <Spinner /> : (
            <>
              <DataTable rows={statement.data.rows.map((r: any, i: number) => ({ id: i, ...r.cells }))} columns={[
                { key: "date", label: "Date", type: "date" }, { key: "description", label: "Transaction" },
                { key: "reference", label: "Reference" },
                { key: "debit", label: "Debit", type: "money", currency: () => p.currency_code },
                { key: "credit", label: "Credit", type: "money", currency: () => p.currency_code },
                { key: "balance", label: "Balance", type: "money", currency: () => p.currency_code },
              ]} />
              <div className="flex flex-wrap gap-4 border-t border-slate-100 p-3 text-xs text-slate-600">
                {Object.entries(statement.data.meta.ageing).map(([label, value]) => (
                  <span key={label}>{label}: <b>{fmtMoney(value, p.currency_code)}</b></span>))}
              </div>
            </>
          )}
        </Card>
      )}
      {tab === "details" && (
        <Card><dl className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
          {fields.filter((f) => f.type !== "checkbox").map((f) => (
            <div key={f.name}><dt className="label">{f.label}</dt><dd>{String(p[f.name] ?? "") || <span className="text-slate-500">-</span>}</dd></div>
          ))}
          <div><dt className="label">Created</dt><dd>{fmtDate(p.created_at)}</dd></div>
        </dl></Card>
      )}
      <Modal title={`Edit ${kind}`} open={editing} onClose={() => setEditing(false)} wide footer={<>
        <button className="btn-secondary" onClick={() => setEditing(false)}>Cancel</button>
        <button className="btn-primary" onClick={async () => {
          try {
            await api.patch(`/${kind}s/${id}`, payloadFrom(fields, values, true));
            toast.success("Saved"); setEditing(false);
            queryClient.invalidateQueries({ queryKey: [kind, id] }); queryClient.invalidateQueries({ queryKey: [`${kind}s`] });
          } catch (e) { toast.error(e); }
        }}>Save</button></>}>
        <FormGrid fields={fields} values={values} editing onChange={(n, v) => setValues((s) => ({ ...s, [n]: v }))} />
      </Modal>
      <Modal title="Email statement" open={emailOpen} onClose={() => setEmailOpen(false)} footer={<>
        <button className="btn-secondary" onClick={() => setEmailOpen(false)}>Cancel</button>
        <button className="btn-primary" onClick={async () => {
          try { await api.post(`/${kind}s/${id}/statement/email`, { to: emailTo, date_from: range.from, date_to: range.to });
            toast.success("Statement sent"); setEmailOpen(false); } catch (e) { toast.error(e); }
        }}>Send</button></>}>
        <Field label="To (comma-separated)"><input className="input" value={emailTo} onChange={(e) => setEmailTo(e.target.value)} /></Field>
      </Modal>
    </div>
  );
}
