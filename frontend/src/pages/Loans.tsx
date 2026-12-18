import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, qs } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDate, fmtMoney, today, titleCase } from "../lib/format";
import { DataTable } from "../components/DataTable";
import { BankPicker } from "../components/pickers";
import { ResourcePage } from "../components/ResourcePage";
import { Card, Field, Modal, Notice, Select, Tabs, useToast } from "../components/ui";
import { Attachments } from "../components/Attachments";

export function LoansPage() {
  const { can } = useAuth();
  const [open, setOpen] = useState<any>(null);
  return (
    <ResourcePage<any> title="Loans" subtitle="Bank loans, director and shareholder loans (owed by the company) and loans the company has made. Each loan has its own ledger account, so the register and the books always agree."
      queryKey={["loans"]} list={() => api.get("/loans")}
      columns={[
        { key: "name", label: "Loan" }, { key: "lender", label: "Counterparty" }, { key: "direction", label: "Type", render: (r) => r.direction === "PAYABLE" ? "Owed by us" : "Owed to us" },
        { key: "interest_rate", label: "Rate %", type: "number" }, { key: "instalment", label: "Instalment", type: "money" },
        { key: "balance", label: "Balance", type: "money" }, { key: "current_portion", label: "Due within 12 months", type: "money" },
        { key: "status", label: "Status", type: "badge" },
      ]}
      fields={[
        { name: "name", label: "Name" }, { name: "lender", label: "Lender / borrower" },
        { name: "direction", label: "Type", type: "select", options: [{ value: "PAYABLE", label: "We borrowed (liability)" }, { value: "RECEIVABLE", label: "We lent (asset)" }], createOnly: true },
        { name: "principal", label: "Principal (R)", type: "money", createOnly: true },
        { name: "interest_rate", label: "Interest rate % per year", type: "number", help: "Prime-linked? Update the rate when prime changes" },
        { name: "start_date", label: "Start date", type: "date", createOnly: true }, { name: "term_months", label: "Term (months)", type: "number" },
        { name: "repayment_amount", label: "Instalment (blank = calculated)", type: "money" },
        { name: "bank_account_id", label: "Bank account", type: "bank" },
        { name: "account_id", label: "Ledger account (blank = create one)", type: "account", createOnly: true,
          accountFilter: (a) => ["NON_CURRENT_LIABILITY", "CURRENT_LIABILITY", "LOAN_RECEIVABLE", "NON_CURRENT_ASSET"].includes(a.sub_type) },
        { name: "is_connected_party", label: "Connected party (director/shareholder) - disclose in the financial statements", type: "checkbox" },
        { name: "notes", label: "Notes (security, covenants...)", type: "textarea" },
      ]}
      defaults={{ direction: "PAYABLE", start_date: today(), term_months: 36, interest_rate: "11.75" }}
      create={(p) => api.post("/loans", p)} update={(r, p) => api.patch(`/loans/${r.id}`, p)} writePermission="loans:write"
      rowActions={(r) => <button className="btn-secondary btn-sm" onClick={() => setOpen(r)}>Open</button>}>
      {open && <LoanDetail loan={open} onClose={() => setOpen(null)} canPost={can("loans:post")} />}
    </ResourcePage>
  );
}

function LoanDetail({ loan, onClose, canPost }: { loan: any; onClose: () => void; canPost: boolean }) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState("transactions");
  const schedule = useQuery({ queryKey: ["loan-schedule", loan.id], queryFn: () => api.get<any[]>(`/loans/${loan.id}/schedule`) });
  const txns = useQuery({ queryKey: ["loan-txns", loan.id], queryFn: () => api.get<any[]>(`/loans/${loan.id}/transactions`) });
  const [form, setForm] = useState<any>({ kind: "REPAYMENT", txn_date: today(), amount: "", interest_portion: "", bank_account_id: loan.bank_account_id, reference: "" });
  async function suggest() {
    const last = (txns.data ?? []).filter((t) => t.kind === "INTEREST").map((t) => t.txn_date).sort().pop() ?? loan.start_date;
    const result = await api.get(`/loans/${loan.id}/suggested-interest${qs({ date_from: last, date_to: form.txn_date })}`);
    setForm((f: any) => ({ ...f, [f.kind === "INTEREST" ? "amount" : "interest_portion"]: result.interest }));
  }
  return (
    <Modal title={loan.name} open onClose={onClose} wide>
      <div className="space-y-3">
        <div className="grid grid-cols-2 gap-2 text-sm md:grid-cols-4">
          <div><div className="label">Balance</div>{fmtMoney(loan.balance)}</div><div><div className="label">Rate</div>{loan.interest_rate}%</div>
          <div><div className="label">Instalment</div>{fmtMoney(loan.instalment)}</div><div><div className="label">Due within 12 months</div>{fmtMoney(loan.current_portion)}</div>
        </div>
        <Tabs active={tab} onChange={setTab} tabs={[{ key: "transactions", label: "Transactions" }, { key: "schedule", label: "Amortisation schedule" }, { key: "files", label: "Agreement" }]} />
        {tab === "transactions" && <>
          {canPost && loan.status === "ACTIVE" && <Card title="Record a transaction">
            <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
              <Field label="Type"><Select value={form.kind} onChange={(v) => setForm({ ...form, kind: v })} options={[{ value: "DRAWDOWN", label: "Drawdown (money received/lent)" },
                { value: "REPAYMENT", label: "Repayment" }, { value: "INTEREST", label: "Interest charged to the loan" }, { value: "FEE", label: "Fee charged to the loan" }]} /></Field>
              <Field label="Date"><input type="date" className="input" value={form.txn_date} onChange={(e) => setForm({ ...form, txn_date: e.target.value })} /></Field>
              <Field label="Amount (R)"><input className="input text-right" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} /></Field>
              {form.kind === "REPAYMENT" && <Field label="of which interest"><input className="input text-right" value={form.interest_portion} onChange={(e) => setForm({ ...form, interest_portion: e.target.value })} /></Field>}
              {["DRAWDOWN", "REPAYMENT"].includes(form.kind) && <Field label="Bank"><BankPicker value={form.bank_account_id} onChange={(v) => setForm({ ...form, bank_account_id: v })} /></Field>}
              <Field label="Reference"><input className="input" value={form.reference} onChange={(e) => setForm({ ...form, reference: e.target.value })} /></Field>
            </div>
            <div className="mt-3 flex gap-2">
              {["REPAYMENT", "INTEREST"].includes(form.kind) && <button className="btn-secondary btn-sm" onClick={suggest}>Suggest interest (daily, 365 days)</button>}
              <button className="btn-primary btn-sm" onClick={async () => { try { await api.post(`/loans/${loan.id}/transactions`, { ...form, interest_portion: form.interest_portion || null,
                reference: form.reference || null }); toast.success("Posted"); queryClient.invalidateQueries({ queryKey: ["loan-txns", loan.id] }); queryClient.invalidateQueries({ queryKey: ["loans"] }); } catch (e) { toast.error(e); } }}>Post</button>
            </div>
            <p className="mt-2 text-xs text-slate-500">If the bank debits interest to the loan account, record "Interest charged" monthly and post repayments with interest 0. Otherwise split each repayment into interest and capital.</p>
          </Card>}
          <DataTable rows={txns.data ?? []} empty="No transactions yet: record the drawdown first." columns={[
            { key: "txn_date", label: "Date", type: "date" }, { key: "kind", label: "Type", render: (r) => titleCase(r.kind) }, { key: "amount", label: "Amount", type: "money" },
            { key: "interest_portion", label: "Interest", type: "money" }, { key: "principal_portion", label: "Capital", type: "money" },
            { key: "reference", label: "Reference" }, { key: "gl_transaction_id", label: "Journal #" }]} />
        </>}
        {tab === "schedule" && <>
          <Notice>Projected annuity schedule from the loan terms (interest monthly in arrears). Actual figures are on the Transactions tab.</Notice>
          <DataTable dense rows={schedule.data ?? []} rowKey={(r) => r.number} columns={[
            { key: "number", label: "#" }, { key: "date", label: "Date", type: "date" }, { key: "opening", label: "Opening", type: "money" },
            { key: "payment", label: "Instalment", type: "money" }, { key: "interest", label: "Interest", type: "money" },
            { key: "capital", label: "Capital", type: "money" }, { key: "closing", label: "Closing", type: "money" }]} />
        </>}
        {tab === "files" && <Attachments entityType="loan" entityId={loan.id} canWrite={canPost} />}
        <p className="text-xs text-slate-400">Started {fmtDate(loan.start_date)} · {loan.term_months} months</p>
      </div>
    </Modal>
  );
}
