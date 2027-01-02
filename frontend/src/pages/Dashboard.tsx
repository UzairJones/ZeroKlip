import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDate, fmtMoney, toNumber } from "../lib/format";
import { Badge, Card, Money, Notice, PageHeader, Spinner, Stat } from "../components/ui";
import { Icon, type IconName } from "../components/icons";
import { themeColor, useTheme } from "../lib/theme";
import { BackupReminder } from "./Phone";

const ACTIONS: { label: string; hint: string; to: string; perm: string; icon: IconName }[] = [
  { label: "New invoice", hint: "Bill a customer", to: "/sales/documents/new?type=INVOICE", perm: "sales:write", icon: "sales" },
  { label: "Record a receipt", hint: "Money in from a customer", to: "/sales/payments/new?kind=RECEIPT", perm: "sales:write", icon: "plus" },
  { label: "Supplier invoice", hint: "Capture a bill", to: "/purchases/documents/new?type=SUPPLIER_INVOICE", perm: "purchases:write", icon: "purchases" },
  { label: "Import statement", hint: "Bank CSV, OFX or QIF", to: "/banking/statements", perm: "banking:write", icon: "bank" },
  { label: "VAT201", hint: "Prepare the VAT return", to: "/tax/vat", perm: "tax:read", icon: "tax" },
  { label: "Reports", hint: "TB, P&L, balance sheet", to: "/reports", perm: "reports:read", icon: "chart" },
];

function QuickActions() {
  const { can } = useAuth();
  const actions = ACTIONS.filter((a) => can(a.perm));
  if (actions.length === 0) return null;
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
      {actions.map((a) => (
        <Link key={a.to} to={a.to}
          className="card group flex items-center gap-3 px-3 py-2.5 hover:border-brand-300 hover:bg-brand-50">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-brand-100 text-brand-700 group-hover:bg-accent group-hover:text-on-accent">
            <Icon name={a.icon} className="h-[18px] w-[18px]" />
          </span>
          <span className="min-w-0">
            <span className="block truncate text-sm font-medium text-slate-900">{a.label}</span>
            <span className="block truncate text-xs text-slate-500">{a.hint}</span>
          </span>
        </Link>
      ))}
    </div>
  );
}

function useChartColors() {
  const { dark } = useTheme();
  // Recomputed whenever the theme flips, because the CSS variables change.
  return {
    dark,
    income: themeColor("brand-600"), expenses: themeColor("amber-500"), grid: themeColor("slate-200"),
    text: themeColor("slate-500"), surface: themeColor("surface"), border: themeColor("slate-200"), ink: themeColor("slate-900"),
  };
}

export function Dashboard() {
  const { me, can } = useAuth();
  const colors = useChartColors();
  const { data, isLoading } = useQuery({ queryKey: ["dashboard"], queryFn: () => api.get<any>("/dashboard") });
  const deadlines = useQuery({ queryKey: ["calendar"], queryFn: () => api.get<any[]>("/compliance/calendar?months=3") });
  if (isLoading || !data) return <Spinner />;
  const upcoming = (deadlines.data ?? []).filter((d) => d.status !== "done").slice(0, 8);
  return (
    <div className="space-y-4">
      <PageHeader title={`Good day, ${me?.full_name.split(" ")[0]}`}
        subtitle={data.year ? `${data.year.name}: ${fmtDate(data.year.start)} to ${fmtDate(data.year.end)}` : undefined} />
      <BackupReminder />
      {data.limited ? <Notice>Your role covers payroll only. Use the Payroll menu.</Notice> : <>
        {data.alerts?.length > 0 && (
          <div className="space-y-2">{data.alerts.map((a: any, i: number) => (
            <Notice key={i} kind={a.level === "danger" ? "danger" : a.level === "warning" ? "warning" : "info"}>{a.text}</Notice>
          ))}</div>
        )}
        <QuickActions />
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
          {data.cash !== undefined && <Stat label="Cash in bank" value={fmtMoney(data.cash)} tone={toNumber(data.cash) < 0 ? "bad" : undefined} />}
          <Stat label="Customers owe" value={fmtMoney(data.receivables.total)}
            sub={<>{fmtMoney(data.receivables.overdue)} overdue ({data.receivables.overdue_count})</>} />
          <Stat label="We owe suppliers" value={fmtMoney(data.payables.total)} sub={<>{fmtMoney(data.payables.overdue)} overdue</>} />
          {data.vat && <Stat label="VAT this period" value={fmtMoney(data.vat.payable_to_date)}
            sub={<>{toNumber(data.vat.payable_to_date) < 0 ? "refund" : "payable"}, due {fmtDate(data.vat.due_date)}</>} />}
          {data.year && <Stat label="Profit this year" value={fmtMoney(data.year.profit)}
            tone={toNumber(data.year.profit) < 0 ? "bad" : "good"} sub={<>Revenue {fmtMoney(data.year.revenue)}</>} />}
        </div>
        <div className="grid gap-4 lg:grid-cols-3">
          <Card title="Income and expenses (12 months)" className="lg:col-span-2">
            <div className="h-72">
              <ResponsiveContainer>
                <BarChart data={data.trend.map((t: any) => ({ ...t, income: toNumber(t.income), expenses: toNumber(t.expenses) }))}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={colors.grid} />
                  <XAxis dataKey="month" tick={{ fontSize: 11, fill: colors.text }} stroke={colors.grid} />
                  <YAxis tick={{ fontSize: 11, fill: colors.text }} stroke={colors.grid} tickFormatter={(v) => `R${Math.round(v / 1000)}k`} />
                  <Tooltip formatter={(v) => fmtMoney(v)} cursor={{ fill: colors.grid, opacity: 0.4 }}
                    contentStyle={{ background: colors.surface, border: `1px solid ${colors.border}`, borderRadius: 6, color: colors.ink }}
                    labelStyle={{ color: colors.ink }} />
                  <Legend formatter={(value) => <span style={{ color: colors.ink }}>{value}</span>} />
                  <Bar dataKey="income" name="Income" fill={colors.income} radius={[3, 3, 0, 0]} />
                  <Bar dataKey="expenses" name="Expenses" fill={colors.expenses} radius={[3, 3, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>
          <Card title="Upcoming deadlines" actions={<Link className="link text-xs" to="/tax/calendar">All</Link>}>
            {upcoming.length === 0 ? <p className="text-sm text-slate-500">Nothing due in the next three months.</p> : (
              <ul className="space-y-2 text-sm">{upcoming.map((d) => (
                <li key={d.title} className="flex items-start justify-between gap-2">
                  <span><span className="font-medium">{fmtDate(d.due)}</span> {d.title}</span><Badge value={d.status} />
                </li>
              ))}</ul>
            )}
          </Card>
        </div>
        <div className="grid gap-4 lg:grid-cols-2">
          {data.banks && (
            <Card title="Bank accounts" bodyClass="card-body overflow-x-auto" actions={can("banking:read") && <Link className="link text-xs" to="/banking/accounts">Open</Link>}>
              <table className="table">
                <thead><tr><th>Account</th><th className="text-right">Ledger balance</th><th>Reconciled to</th><th>Unmatched</th></tr></thead>
                <tbody>{data.banks.map((b: any) => (
                  <tr key={b.id}><td>{b.name}</td><td className="num"><Money value={b.balance} /></td>
                    <td>{fmtDate(b.last_reconciled) || <span className="text-amber-700">never</span>}</td>
                    <td>{b.unmatched_lines || ""}</td></tr>
                ))}</tbody>
              </table>
            </Card>
          )}
          <Card title="Largest expenses this year">
            {(data.top_expenses ?? []).length === 0 ? <p className="text-sm text-slate-500">No expenses yet.</p> : (
              <table className="table"><tbody>{data.top_expenses.map((e: any) => (
                <tr key={e.account}><td>{e.account}</td><td className="num"><Money value={e.amount} /></td></tr>
              ))}</tbody></table>
            )}
          </Card>
        </div>
      </>}
    </div>
  );
}
