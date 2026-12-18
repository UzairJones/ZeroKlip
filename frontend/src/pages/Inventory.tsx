import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDate, fmtMoney, today, toNumber } from "../lib/format";
import { DataTable } from "../components/DataTable";
import { AccountPicker } from "../components/pickers";
import { ResourcePage } from "../components/ResourcePage";
import { Field, Modal, useToast } from "../components/ui";

export function ItemsPage() {
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [adjust, setAdjust] = useState<any>(null);
  const [history, setHistory] = useState<any>(null);
  const movements = useQuery({ queryKey: ["movements", history?.id], enabled: !!history, queryFn: () => api.get<any[]>(`/items/${history.id}/movements`) });
  return (
    <ResourcePage<any> title="Items and stock" subtitle="Services you sell (subscriptions, consulting hours) and stock items. Stock items keep a quantity and a weighted average cost; selling one posts cost of sales."
      queryKey={["items"]} list={() => api.get("/items?include_inactive=true")}
      search={(r, q) => `${r.code} ${r.name}`.toLowerCase().includes(q)}
      columns={[
        { key: "code", label: "Code" }, { key: "name", label: "Name" }, { key: "item_type", label: "Type" }, { key: "unit", label: "Unit" },
        { key: "sales_price", label: "Selling price (excl.)", type: "money" }, { key: "quantity_on_hand", label: "On hand", type: "number",
          render: (r) => r.item_type === "STOCK" ? toNumber(r.quantity_on_hand) : "" },
        { key: "average_cost", label: "Average cost", type: "money", render: (r) => r.item_type === "STOCK" ? fmtMoney(r.average_cost) : "" },
        { key: "is_active", label: "Active", type: "bool" },
      ]}
      fields={[
        { name: "code", label: "Code" }, { name: "name", label: "Name" },
        { name: "item_type", label: "Type", type: "select", options: [{ value: "SERVICE", label: "Service" }, { value: "STOCK", label: "Stock item (tracked)" }, { value: "NON_STOCK", label: "Non-stock item" }] },
        { name: "unit", label: "Unit (each, hour, month...)" },
        { name: "sales_price", label: "Selling price excl. VAT", type: "money" }, { name: "purchase_price", label: "Purchase price excl. VAT", type: "money" },
        { name: "income_account_id", label: "Income account", type: "account", accountFilter: (a) => a.account_type === "INCOME" },
        { name: "expense_account_id", label: "Expense / cost of sales account", type: "account", accountFilter: (a) => a.account_type === "EXPENSE" },
        { name: "sales_tax_code_id", label: "Sales VAT code", type: "taxcode", direction: "OUTPUT" },
        { name: "purchase_tax_code_id", label: "Purchase VAT code", type: "taxcode", direction: "INPUT" },
        { name: "reorder_level", label: "Reorder level", type: "number", visible: (v) => v.item_type === "STOCK" },
        { name: "is_active", label: "Active", type: "checkbox" }, { name: "description", label: "Description", type: "textarea" },
      ]}
      defaults={{ item_type: "SERVICE", unit: "each", sales_price: "0", purchase_price: "0", is_active: true }}
      create={(p) => api.post("/items", p)} update={(r, p) => api.put(`/items/${r.id}`, { ...p, code: p.code ?? r.code })}
      remove={(r) => api.del(`/items/${r.id}`)} writePermission="inventory:write"
      rowActions={(r) => r.item_type === "STOCK" && <>
        <button className="btn-ghost btn-sm" onClick={() => setHistory(r)}>History</button>
        {can("inventory:write") && <button className="btn-secondary btn-sm" onClick={() => setAdjust({ item: r, quantity: "", adjustment_date: today(), reason: "", unit_cost: "" })}>Adjust</button>}</>}>
      <Modal title={`Adjust stock: ${adjust?.item?.name ?? ""}`} open={!!adjust} onClose={() => setAdjust(null)} footer={<>
        <button className="btn-secondary" onClick={() => setAdjust(null)}>Cancel</button>
        <button className="btn-primary" onClick={async () => {
          try { await api.post(`/items/${adjust.item.id}/adjust`, { quantity: adjust.quantity, adjustment_date: adjust.adjustment_date, reason: adjust.reason,
            unit_cost: adjust.unit_cost || null, account_id: adjust.account_id ?? null }); toast.success("Stock adjusted"); setAdjust(null); queryClient.invalidateQueries({ queryKey: ["items"] }); }
          catch (e) { toast.error(e); } }}>Post adjustment</button></>}>
        {adjust && <div className="grid grid-cols-2 gap-3">
          <Field label="Quantity (+ add, - remove)"><input className="input text-right" value={adjust.quantity} onChange={(e) => setAdjust({ ...adjust, quantity: e.target.value })} /></Field>
          <Field label="Date"><input type="date" className="input" value={adjust.adjustment_date} onChange={(e) => setAdjust({ ...adjust, adjustment_date: e.target.value })} /></Field>
          <Field label="Unit cost for additions (blank = average)"><input className="input text-right" value={adjust.unit_cost} onChange={(e) => setAdjust({ ...adjust, unit_cost: e.target.value })} /></Field>
          <Field label="Reason (e.g. stock count, damaged)"><input className="input" value={adjust.reason} onChange={(e) => setAdjust({ ...adjust, reason: e.target.value })} /></Field>
          <Field label="Offset account" help="Blank = 5050 Stock adjustments. Choose 3900 Opening balance suspense for take-on stock." className="col-span-2">
            <AccountPicker value={adjust.account_id ?? null} onChange={(v) => setAdjust({ ...adjust, account_id: v })} placeholder="5050 Stock adjustments (default)" /></Field>
        </div>}
      </Modal>
      <Modal title={`Stock movements: ${history?.name ?? ""}`} open={!!history} onClose={() => setHistory(null)} wide>
        <DataTable rows={movements.data ?? []} columns={[{ key: "movement_date", label: "Date", type: "date" }, { key: "source_type", label: "Source" },
          { key: "reference", label: "Reference" }, { key: "quantity", label: "Qty", type: "number" }, { key: "unit_cost", label: "Unit cost", type: "money" },
          { key: "value", label: "Value", type: "money" }, { key: "balance_quantity", label: "Balance", type: "number" },
          { key: "created_at", label: "Captured", render: (r) => fmtDate(r.created_at) }]} />
      </Modal>
    </ResourcePage>
  );
}
