import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDate, fmtMoney, today } from "../lib/format";
import { useItems } from "../lib/lookups";
import { DataTable } from "../components/DataTable";
import { AccountPicker, ItemPicker, PartyPicker, TaxCodePicker } from "../components/pickers";
import { Badge, Card, Checkbox, Field, Modal, PageHeader, Select, Spinner, useToast } from "../components/ui";

type Line = { item_id: number | null; description: string; quantity: string; unit_price: string; tax_code_id: number | null; account_id: number | null };

export function RecurringPage() {
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { data: items = [] } = useItems();
  const { data, isLoading } = useQuery({ queryKey: ["recurring"], queryFn: () => api.get<any[]>("/sales/recurring") });
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<any>(null);
  const [form, setForm] = useState<any>({});
  function start(row?: any) {
    setEditing(row ?? null);
    setForm(row ? { name: row.name, frequency: row.frequency, next_run_date: row.next_run_date, end_date: row.end_date ?? "",
      auto_post: row.auto_post, is_active: row.is_active, party_id: row.template.customer_id, reference: row.template.reference ?? "",
      lines: row.template.lines.map((l: any) => ({ item_id: l.item_id, description: l.description, quantity: l.quantity,
        unit_price: l.unit_price, tax_code_id: l.tax_code_id, account_id: l.account_id })) }
      : { name: "", frequency: "MONTHLY", next_run_date: today(), end_date: "", auto_post: false, is_active: true, party_id: null,
        reference: "", lines: [{ item_id: null, description: "", quantity: "1", unit_price: "", tax_code_id: null, account_id: null }] });
    setOpen(true);
  }
  const setLine = (i: number, patch: Partial<Line>) => setForm((f: any) => ({ ...f, lines: f.lines.map((l: Line, j: number) => (j === i ? { ...l, ...patch } : l)) }));
  async function save() {
    const body = { name: form.name, frequency: form.frequency, next_run_date: form.next_run_date, end_date: form.end_date || null,
      auto_post: form.auto_post, is_active: form.is_active,
      template: { doc_type: "INVOICE", party_id: form.party_id, doc_date: form.next_run_date, reference: form.reference || null,
        lines: form.lines.map((l: Line) => ({ ...l, discount_percent: "0", cost_centre_id: null })) } };
    try {
      if (editing) await api.put(`/sales/recurring/${editing.id}`, body); else await api.post("/sales/recurring", body);
      toast.success("Saved"); setOpen(false); queryClient.invalidateQueries({ queryKey: ["recurring"] });
    } catch (e) { toast.error(e); }
  }
  return (
    <div>
      <PageHeader title="Recurring invoices" subtitle="Subscriptions and retainers. Due invoices are created as drafts (or posted, if set) every hour, or when you click Run now."
        actions={can("sales:write") && <>
          <button className="btn-secondary" onClick={async () => {
            try { const r = await api.post("/sales/recurring/run"); toast.success(`${r.created.length} invoice(s) created`); queryClient.invalidateQueries({ queryKey: ["recurring"] }); }
            catch (e) { toast.error(e); } }}>Run now</button>
          <button className="btn-primary" onClick={() => start()}>New recurring invoice</button></>} />
      <Card bodyClass="">{isLoading ? <Spinner /> : <DataTable rows={data ?? []} onRowClick={can("sales:write") ? start : undefined} columns={[
        { key: "name", label: "Name" }, { key: "customer", label: "Customer", render: (r) => r.template?.party_name },
        { key: "frequency", label: "Frequency" }, { key: "next_run_date", label: "Next invoice", type: "date" },
        { key: "end_date", label: "Ends", type: "date" }, { key: "total", label: "Amount", render: (r) => fmtMoney(r.template?.total, r.template?.currency_code) },
        { key: "auto_post", label: "Auto post", type: "bool" }, { key: "is_active", label: "Status", render: (r) => <Badge value={r.is_active ? "ACTIVE" : "CLOSED"} /> },
        { key: "last_run_at", label: "Last run", render: (r) => fmtDate(r.last_run_at) },
      ]} />}</Card>
      <Modal title={editing ? "Edit recurring invoice" : "New recurring invoice"} open={open} onClose={() => setOpen(false)} wide footer={<>
        <button className="btn-secondary" onClick={() => setOpen(false)}>Cancel</button><button className="btn-primary" onClick={save}>Save</button></>}>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          <Field label="Name"><input className="input" value={form.name ?? ""} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
          <Field label="Customer"><PartyPicker kind="customer" value={form.party_id} onChange={(v) => setForm({ ...form, party_id: v })} /></Field>
          <Field label="Reference"><input className="input" value={form.reference ?? ""} onChange={(e) => setForm({ ...form, reference: e.target.value })} /></Field>
          <Field label="Frequency"><Select value={form.frequency} onChange={(v) => setForm({ ...form, frequency: v })}
            options={["WEEKLY", "MONTHLY", "QUARTERLY", "ANNUALLY"].map((f) => ({ value: f, label: f.charAt(0) + f.slice(1).toLowerCase() }))} /></Field>
          <Field label="Next invoice date"><input type="date" className="input" value={form.next_run_date ?? ""} onChange={(e) => setForm({ ...form, next_run_date: e.target.value })} /></Field>
          <Field label="End date (optional)"><input type="date" className="input" value={form.end_date ?? ""} onChange={(e) => setForm({ ...form, end_date: e.target.value })} /></Field>
          <Checkbox checked={!!form.auto_post} onChange={(v) => setForm({ ...form, auto_post: v })} label="Post automatically" help="Otherwise drafts wait for review" />
          <Checkbox checked={!!form.is_active} onChange={(v) => setForm({ ...form, is_active: v })} label="Active" />
        </div>
        <table className="table mt-4">
          <thead><tr><th>Item</th><th>Description</th><th>Qty</th><th>Price (excl.)</th><th>VAT</th><th>Income account</th></tr></thead>
          <tbody>{(form.lines ?? []).map((l: Line, i: number) => (
            <tr key={i}>
              <td><ItemPicker className="input-sm" value={l.item_id} onChange={(v) => {
                const item = items.find((x) => x.id === v);
                setLine(i, item ? { item_id: v, description: item.name, unit_price: item.sales_price, tax_code_id: item.sales_tax_code_id, account_id: item.income_account_id } : { item_id: null });
              }} /></td>
              <td><input className="input-sm" value={l.description} onChange={(e) => setLine(i, { description: e.target.value })} /></td>
              <td><input className="input-sm w-16 text-right" value={l.quantity} onChange={(e) => setLine(i, { quantity: e.target.value })} /></td>
              <td><input className="input-sm w-28 text-right" value={l.unit_price} onChange={(e) => setLine(i, { unit_price: e.target.value })} /></td>
              <td><TaxCodePicker className="input-sm" direction="OUTPUT" value={l.tax_code_id} onChange={(v) => setLine(i, { tax_code_id: v })} /></td>
              <td><AccountPicker className="input-sm" value={l.account_id} filter={(a) => a.account_type === "INCOME"} onChange={(v) => setLine(i, { account_id: v })} /></td>
            </tr>))}</tbody>
        </table>
        <button className="btn-secondary btn-sm mt-2" onClick={() => setForm({ ...form, lines: [...form.lines, { item_id: null, description: "", quantity: "1", unit_price: "", tax_code_id: null, account_id: null }] })}>Add line</button>
      </Modal>
    </div>
  );
}
