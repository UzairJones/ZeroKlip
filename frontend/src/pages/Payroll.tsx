import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { api, downloadFile, openFile } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDate, fmtMoney, MONTHS, today, toNumber } from "../lib/format";
import { DataTable } from "../components/DataTable";
import { FormGrid, payloadFrom, ResourcePage, type FieldDef } from "../components/ResourcePage";
import { BankPicker } from "../components/pickers";
import { Badge, Card, ConfirmButton, Field, Modal, Notice, PageHeader, Select, Spinner, useToast } from "../components/ui";

const EMPLOYEE_FIELDS: FieldDef[] = [
  { name: "employee_number", label: "Employee number (blank = automatic)" }, { name: "first_name", label: "First names" },
  { name: "last_name", label: "Surname" }, { name: "id_number", label: "SA ID number", help: "Checked (Luhn); fills in the date of birth. Stored encrypted." },
  { name: "passport_number", label: "Passport number (non-SA citizens)" }, { name: "date_of_birth", label: "Date of birth", type: "date" },
  { name: "tax_number", label: "SARS income tax number" }, { name: "job_title", label: "Occupation / job title" }, { name: "department", label: "Department" },
  { name: "email", label: "Email", type: "email" }, { name: "phone", label: "Phone" }, { name: "start_date", label: "Start date", type: "date" },
  { name: "termination_date", label: "Termination date", type: "date" }, { name: "termination_reason", label: "Termination reason" },
  { name: "basic_salary", label: "Basic salary per month (R)", type: "money" }, { name: "hours_per_month", label: "Ordinary hours per month", type: "money" },
  { name: "medical_aid_members", label: "Medical aid members (incl. dependants)", type: "number", help: "For the s6A medical tax credit" },
  { name: "bank_name", label: "Bank" }, { name: "branch_code", label: "Branch code" }, { name: "bank_account_number", label: "Bank account number" },
  { name: "bank_account_type", label: "Account type" },
  { name: "uif_exempt", label: "Not a UIF contributor (e.g. under 24 hours a month)", type: "checkbox" },
  { name: "eti_eligible", label: "Qualifies for the Employment Tax Incentive (18-29, under R7 500, paid at least minimum wage)", type: "checkbox" },
  { name: "is_active", label: "Active", type: "checkbox" }, { name: "address", label: "Address", type: "textarea" },
];

export function EmployeesPage() {
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const payItems = useQuery({ queryKey: ["pay-items"], queryFn: () => api.get<any[]>("/payroll/pay-items") });
  const [editing, setEditing] = useState<any>(null);
  const recurringItems = (payItems.data ?? []).filter((i) => i.code !== "BASIC" && i.is_active);
  async function open(row?: any) {
    if (!row) return setEditing({ values: { start_date: today(), basic_salary: "0", hours_per_month: "173.33", medical_aid_members: 0, is_active: true }, items: {} });
    const full = await api.get(`/payroll/employees/${row.id}`);
    setEditing({ id: row.id, values: full, items: Object.fromEntries(full.pay_items.map((p: any) => [p.pay_item_id, p.amount])) });
  }
  async function reveal() {
    try { const full = await api.get(`/payroll/employees/${editing.id}?reveal=true`); setEditing({ ...editing, values: { ...editing.values, ...Object.fromEntries(
      ["id_number", "passport_number", "tax_number", "bank_account_number"].map((k) => [k, full[k]])) } }); } catch (e) { toast.error(e); }
  }
  async function save() {
    try {
      const body = { ...payloadFrom(EMPLOYEE_FIELDS, editing.values, false), pay_items: Object.entries(editing.items)
        .filter(([, v]) => toNumber(v) > 0).map(([id, amount]) => ({ pay_item_id: Number(id), amount: String(amount) })) };
      if (editing.id) await api.put(`/payroll/employees/${editing.id}`, body); else await api.post("/payroll/employees", body);
      toast.success("Saved"); setEditing(null); queryClient.invalidateQueries({ queryKey: ["employees"] });
    } catch (e) { toast.error(e); }
  }
  return (
    <>
      <ResourcePage<any> title="Employees" subtitle="ID, tax and bank numbers are encrypted and masked; viewing them is recorded in the audit trail."
        queryKey={["employees"]} list={() => api.get("/payroll/employees?include_inactive=true")}
        search={(r, q) => `${r.employee_number} ${r.first_name} ${r.last_name}`.toLowerCase().includes(q)}
        columns={[{ key: "employee_number", label: "Number" }, { key: "name", label: "Name", render: (r) => `${r.first_name} ${r.last_name}` },
          { key: "job_title", label: "Occupation" }, { key: "start_date", label: "Started", type: "date" },
          { key: "basic_salary", label: "Basic salary", type: "money" }, { key: "id_number", label: "ID number" }, { key: "is_active", label: "Active", type: "bool" }]}
        fields={[]} onRowOpen={(r) => open(r)} writePermission="payroll:write"
        headerActions={can("payroll:write") && <button className="btn-primary" onClick={() => open()}>Add employee</button>} />
      <Modal title={editing?.id ? "Edit employee" : "Add employee"} open={!!editing} onClose={() => setEditing(null)} wide footer={<>
        {editing?.id && can("payroll:sensitive") && <button className="btn-secondary mr-auto" onClick={reveal}>Show ID, tax and bank numbers</button>}
        <button className="btn-secondary" onClick={() => setEditing(null)}>Cancel</button>
        {can("payroll:write") && <button className="btn-primary" onClick={save}>Save</button>}</>}>
        {editing && <div className="space-y-4">
          <FormGrid fields={EMPLOYEE_FIELDS} values={editing.values} onChange={(n, v) => setEditing({ ...editing, values: { ...editing.values, [n]: v } })} />
          <div>
            <h3 className="mb-2">Recurring monthly pay items</h3>
            <div className="grid grid-cols-1 gap-2 md:grid-cols-2">{recurringItems.map((item) => (
              <Field key={item.id} label={`${item.name}${item.sars_code ? ` (${item.sars_code})` : ""}`}>
                <input className="input text-right" value={editing.items[item.id] ?? ""} placeholder="0.00"
                  onChange={(e) => setEditing({ ...editing, items: { ...editing.items, [item.id]: e.target.value } })} />
              </Field>))}</div>
          </div>
        </div>}
      </Modal>
    </>
  );
}

export function PayItemsPage() {
  return (
    <ResourcePage<any> title="Pay items" subtitle="Earnings, fringe benefits, deductions and employer contributions with their SARS source codes. Check the UIF and SDL flags against current SARS guidance."
      queryKey={["pay-items"]} list={() => api.get("/payroll/pay-items")}
      columns={[{ key: "code", label: "Code" }, { key: "name", label: "Name" }, { key: "kind", label: "Kind" }, { key: "sars_code", label: "SARS code" },
        { key: "taxable_percent", label: "Taxable %", type: "number" }, { key: "uif", label: "UIF", type: "bool" }, { key: "sdl", label: "SDL", type: "bool" },
        { key: "retirement_fund", label: "Retirement", type: "bool" }, { key: "medical_aid", label: "Medical", type: "bool" }, { key: "annual_payment", label: "Annual payment", type: "bool" }]}
      fields={[{ name: "code", label: "Code (CAPITALS)", readOnlyOnEdit: true }, { name: "name", label: "Name" },
        { name: "kind", label: "Kind", type: "select", options: ["EARNING", "FRINGE_BENEFIT", "DEDUCTION", "EMPLOYER_CONTRIBUTION"].map((k) => ({ value: k, label: k.replace("_", " ").toLowerCase() })), readOnlyOnEdit: true },
        { name: "sars_code", label: "SARS source code (IRP5)" }, { name: "taxable_percent", label: "Taxable %", type: "money", help: "e.g. 80 for a travel allowance" },
        { name: "uif", label: "Counts for UIF", type: "checkbox" }, { name: "sdl", label: "Counts for SDL", type: "checkbox" },
        { name: "retirement_fund", label: "Retirement fund contribution (deductible up to 27.5%)", type: "checkbox" },
        { name: "medical_aid", label: "Medical scheme contribution (medical tax credit)", type: "checkbox" },
        { name: "annual_payment", label: "Annual payment (bonus): taxed in full in the month paid", type: "checkbox" },
        { name: "account_id", label: "Expense account", type: "account" }, { name: "liability_account_id", label: "Liability account (paid over to)", type: "account" },
        { name: "is_active", label: "Active", type: "checkbox" }]}
      defaults={{ kind: "EARNING", taxable_percent: "100", uif: true, sdl: true, is_active: true }}
      create={(p) => api.post("/payroll/pay-items", p)} update={(r, p) => api.put(`/payroll/pay-items/${r.id}`, { ...p, code: r.code, kind: r.kind })}
      writePermission="payroll:write" />
  );
}

export function PayrollRunsPage() {
  const { can } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const { data, isLoading } = useQuery({ queryKey: ["payroll-runs"], queryFn: () => api.get<any[]>("/payroll/runs") });
  const now = new Date();
  const [form, setForm] = useState<any>(null);
  return (
    <div>
      <PageHeader title="Payroll runs" subtitle="One run per month: payslips are generated from each employee's salary and recurring items, PAYE/UIF/SDL are calculated with the SARS tables, and finalising posts the payroll journal."
        actions={can("payroll:write") && <button className="btn-primary" onClick={() => setForm({ period_year: now.getFullYear(), period_month: now.getMonth() + 1, pay_date: today() })}>New payroll</button>} />
      <Card bodyClass="">{isLoading ? <Spinner /> : <DataTable rows={data ?? []} onRowClick={(r) => navigate(`/payroll/runs/${r.id}`)} columns={[
        { key: "period", label: "Period", render: (r) => `${MONTHS[r.period_month - 1]} ${r.period_year}` }, { key: "pay_date", label: "Pay date", type: "date" },
        { key: "employees", label: "Employees", type: "number", render: (r) => r.employees }, { key: "net_pay", label: "Net pay", type: "money" },
        { key: "paye", label: "PAYE", type: "money" }, { key: "total_payable", label: "EMP201 payable", type: "money" },
        { key: "status", label: "Status", type: "badge" }, { key: "emp201_paid", label: "EMP201 paid", type: "bool" }]} />}</Card>
      <Modal title="New payroll" open={!!form} onClose={() => setForm(null)} footer={<>
        <button className="btn-secondary" onClick={() => setForm(null)}>Cancel</button>
        <button className="btn-primary" onClick={async () => { try { const run = await api.post("/payroll/runs", form); navigate(`/payroll/runs/${run.id}`); } catch (e) { toast.error(e); } }}>Create</button></>}>
        {form && <div className="grid grid-cols-3 gap-3">
          <Field label="Month"><Select value={form.period_month} onChange={(v) => setForm({ ...form, period_month: Number(v) })} options={MONTHS.map((m, i) => ({ value: i + 1, label: m }))} /></Field>
          <Field label="Year"><input className="input" type="number" value={form.period_year} onChange={(e) => setForm({ ...form, period_year: Number(e.target.value) })} /></Field>
          <Field label="Pay date"><input type="date" className="input" value={form.pay_date} onChange={(e) => setForm({ ...form, pay_date: e.target.value })} /></Field>
        </div>}
      </Modal>
    </div>
  );
}

export function PayrollRunPage() {
  const { id } = useParams();
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { data: run, isLoading } = useQuery({ queryKey: ["payroll-run", id], queryFn: () => api.get<any>(`/payroll/runs/${id}`) });
  const payItems = useQuery({ queryKey: ["pay-items"], queryFn: () => api.get<any[]>("/payroll/pay-items") });
  const [slip, setSlip] = useState<any>(null);
  const [pay, setPay] = useState<any>(null);
  if (isLoading || !run) return <Spinner />;
  const draft = run.status === "DRAFT";
  const itemName = (itemId: number) => payItems.data?.find((p) => p.id === itemId)?.name ?? itemId;
  const refresh = () => { queryClient.invalidateQueries({ queryKey: ["payroll-run", id] }); queryClient.invalidateQueries({ queryKey: ["payroll-runs"] }); };
  return (
    <div className="space-y-4">
      <PageHeader title={`Payroll ${MONTHS[run.period_month - 1]} ${run.period_year}`} subtitle={<span className="flex items-center gap-2"><Badge value={run.status} />
        Tax year {run.tax_year - 1}/{run.tax_year} · pay date {fmtDate(run.pay_date)}</span>}
        actions={<>
          {draft && can("payroll:write") && <button className="btn-secondary" onClick={async () => { await api.post(`/payroll/runs/${id}/regenerate`); refresh(); toast.success("Payslips regenerated from employee records"); }}>Regenerate</button>}
          {draft && can("payroll:write") && <ConfirmButton label="Delete" className="btn-danger" title="Delete this draft payroll?" message="Payslips are removed."
            onConfirm={async () => { await api.del(`/payroll/runs/${id}`); navigate("/payroll/runs"); }} />}
          {draft && can("payroll:post") && <ConfirmButton label="Finalise and post" className="btn-primary" title="Finalise payroll"
            message="The payroll journal is posted (salaries, PAYE, UIF, SDL, deductions, net pay) and payslips are locked." onConfirm={async () => { await api.post(`/payroll/runs/${id}/finalise`); refresh(); }} />}
          {!draft && !run.salaries_paid && can("payroll:post") && <button className="btn-secondary" onClick={() => setPay({ type: "salaries", bank_account_id: null, payment_date: run.pay_date })}>Pay net salaries</button>}
          {!draft && !run.emp201_paid && can("payroll:post") && <button className="btn-primary" onClick={() => setPay({ type: "emp201", bank_account_id: null, payment_date: run.emp201.due_date, reference: "" })}>Record EMP201 payment</button>}
        </>} />
      <div className="grid gap-3 md:grid-cols-6">
        {[["Gross pay", run.totals.gross_earnings], ["Net pay", run.totals.net_pay], ["PAYE", run.emp201.paye], ["UIF (employee + employer)", run.emp201.uif],
          ["SDL", run.emp201.sdl], ["ETI used", run.emp201.eti_utilised]].map(([label, value]) => (
          <Card key={label as string}><div className="label">{label}</div><div className="text-lg font-semibold">{fmtMoney(value)}</div></Card>))}
      </div>
      <Notice kind={run.emp201_paid ? "success" : "info"}>EMP201 for {run.emp201.period}: <b>{fmtMoney(run.emp201.total_payable)}</b> due by {fmtDate(run.emp201.due_date)} on SARS eFiling
        {toNumber(run.emp201.eti_carried_forward) > 0 && <> (ETI of {fmtMoney(run.emp201.eti_carried_forward)} carried forward)</>}{run.emp201_paid && " - recorded as paid"}.</Notice>
      <Card title="Payslips" bodyClass="">
        <DataTable rows={run.payslips} onRowClick={(r) => setSlip({ ...r, editLines: r.lines.map((l: any) => ({ ...l })) })} columns={[
          { key: "employee_number", label: "No." }, { key: "name", label: "Employee" }, { key: "gross_earnings", label: "Gross", type: "money" },
          { key: "taxable_income", label: "Taxable", type: "money" }, { key: "paye", label: "PAYE", type: "money" }, { key: "uif_employee", label: "UIF", type: "money" },
          { key: "total_deductions", label: "Deductions", type: "money" }, { key: "net_pay", label: "Net pay", type: "money" },
          { key: "sdl", label: "SDL", type: "money" }, { key: "eti", label: "ETI", type: "money" },
          { key: "pdf", label: "", sortable: false, render: (r) => <button className="btn-ghost btn-sm" onClick={(e) => { e.stopPropagation(); openFile(`/payroll/payslips/${r.id}/pdf`); }}>Payslip</button> }]} />
      </Card>
      <Modal title={`Payslip: ${slip?.name ?? ""}`} open={!!slip} onClose={() => setSlip(null)} wide footer={<>
        <button className="btn-secondary" onClick={() => setSlip(null)}>Close</button>
        {draft && can("payroll:write") && <button className="btn-primary" onClick={async () => {
          try { await api.put(`/payroll/payslips/${slip.id}`, { lines: slip.editLines.filter((l: any) => l.pay_item_id).map((l: any) => ({ pay_item_id: l.pay_item_id, amount: String(l.amount || "0"), note: l.note || null })),
            hours_worked: slip.hours_worked || null }); toast.success("Recalculated"); setSlip(null); refresh(); } catch (e) { toast.error(e); } }}>Save and recalculate</button>}</>}>
        {slip && <div className="space-y-3 text-sm">
          <table className="table"><thead><tr><th>Pay item</th><th className="w-40 text-right">Amount</th><th>Note</th><th /></tr></thead>
            <tbody>{slip.editLines.map((l: any, i: number) => (
              <tr key={i}><td>{draft ? <Select className="input-sm" value={l.pay_item_id} onChange={(v) => setSlip({ ...slip, editLines: slip.editLines.map((x: any, j: number) => j === i ? { ...x, pay_item_id: Number(v) } : x) })}
                options={(payItems.data ?? []).map((p) => ({ value: p.id, label: `${p.name} (${p.kind.toLowerCase()})` }))} /> : itemName(l.pay_item_id)}</td>
                <td>{draft ? <input className="input-sm text-right" value={l.amount} onChange={(e) => setSlip({ ...slip, editLines: slip.editLines.map((x: any, j: number) => j === i ? { ...x, amount: e.target.value } : x) })} /> : fmtMoney(l.amount)}</td>
                <td>{draft ? <input className="input-sm" value={l.note ?? ""} onChange={(e) => setSlip({ ...slip, editLines: slip.editLines.map((x: any, j: number) => j === i ? { ...x, note: e.target.value } : x) })} /> : l.note}</td>
                <td>{draft && <button className="btn-ghost btn-sm" onClick={() => setSlip({ ...slip, editLines: slip.editLines.filter((_: any, j: number) => j !== i) })}>x</button>}</td></tr>))}</tbody></table>
          {draft && <button className="btn-secondary btn-sm" onClick={() => setSlip({ ...slip, editLines: [...slip.editLines, { pay_item_id: null, amount: "", note: "" }] })}>Add item (bonus, overtime...)</button>}
          <div className="grid grid-cols-2 gap-2 rounded-md bg-slate-50 p-3 md:grid-cols-4">
            <div>PAYE <b>{fmtMoney(slip.paye)}</b></div><div>UIF <b>{fmtMoney(slip.uif_employee)}</b></div><div>Medical credit <b>{fmtMoney(slip.medical_credit)}</b></div><div>Net pay <b>{fmtMoney(slip.net_pay)}</b></div>
            <div className="col-span-2 text-xs text-slate-500 md:col-span-4">Annual equivalent {fmtMoney(slip.details?.annual_equivalent)} · age at tax year-end {slip.details?.age_at_year_end ?? "unknown"} ·
              tax on annual equivalent {fmtMoney(slip.details?.tax_on_annual_equivalent)}{toNumber(slip.details?.annual_payments) > 0 && <> · tax on bonus {fmtMoney(slip.details?.tax_on_annual_payments)}</>}</div>
          </div>
        </div>}
      </Modal>
      <Modal title={pay?.type === "emp201" ? "Record EMP201 payment to SARS" : "Pay net salaries"} open={!!pay} onClose={() => setPay(null)} footer={<>
        <button className="btn-secondary" onClick={() => setPay(null)}>Cancel</button>
        <button className="btn-primary" onClick={async () => { try {
          if (pay.type === "emp201") await api.post(`/payroll/runs/${id}/pay-emp201`, { bank_account_id: pay.bank_account_id, payment_date: pay.payment_date, reference: pay.reference || null });
          else await api.post(`/payroll/runs/${id}/pay-salaries`, { bank_account_id: pay.bank_account_id, payment_date: pay.payment_date });
          toast.success("Posted"); setPay(null); refresh(); } catch (e) { toast.error(e); } }}>Post payment</button></>}>
        {pay && <div className="grid grid-cols-2 gap-3">
          <Field label="Bank account"><BankPicker value={pay.bank_account_id} onChange={(v) => setPay({ ...pay, bank_account_id: v })} /></Field>
          <Field label="Payment date"><input type="date" className="input" value={pay.payment_date} onChange={(e) => setPay({ ...pay, payment_date: e.target.value })} /></Field>
          {pay.type === "emp201" && <Field label="SARS payment reference (PRN)" className="col-span-2"><input className="input" value={pay.reference} onChange={(e) => setPay({ ...pay, reference: e.target.value })} /></Field>}
          <p className="col-span-2 text-xs text-slate-500">{pay.type === "emp201" ? `Pays ${fmtMoney(run.emp201.total_payable)}: PAYE, UIF and SDL less ETI.` : `Pays ${fmtMoney(run.totals.net_pay)} as one cashbook payment to the salaries control account.`}</p>
        </div>}
      </Modal>
    </div>
  );
}

export function Irp5Page() {
  const now = new Date();
  const [year, setYear] = useState(now.getMonth() >= 2 ? now.getFullYear() + 1 : now.getFullYear());
  const { data, isLoading } = useQuery({ queryKey: ["irp5", year], queryFn: () => api.get<any[]>(`/payroll/irp5?tax_year=${year}`) });
  const codes = Array.from(new Set((data ?? []).flatMap((r) => Object.keys(r.codes)))).sort();
  return (
    <div>
      <PageHeader title="IRP5 / EMP501 data" subtitle="Totals per SARS source code for each employee for the tax year, to complete the EMP501 reconciliation and IRP5 certificates on e@syFile / eFiling."
        actions={<><input aria-label="Tax year" className="input w-28" type="number" value={year} onChange={(e) => setYear(Number(e.target.value))} />
          <button className="btn-secondary" onClick={() => downloadFile(`/payroll/irp5?tax_year=${year}&format=csv`)}>CSV</button></>} />
      <Notice>Tax year {year - 1}/{year}: 1 March {year - 1} to the end of February {year}. 3699 = gross remuneration; 4102 PAYE; 4141 UIF; 4142 SDL; 4149 total; 4116 medical credit; 4005 medical contributions (employee + employer).</Notice>
      <Card className="mt-3" bodyClass="">{isLoading ? <Spinner /> : <DataTable dense rows={data ?? []} rowKey={(r) => r.employee_id} columns={[
        { key: "employee_number", label: "No." }, { key: "name", label: "Employee" }, { key: "periods", label: "Months" },
        ...codes.map((code) => ({ key: code, label: code, className: "num", render: (r: any) => r.codes[code] ? fmtMoney(r.codes[code]).replace("R ", "") : "" }))]} />}</Card>
    </div>
  );
}
