import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, downloadFile, qs } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDateTime, MONTHS } from "../lib/format";
import { useMeta } from "../lib/lookups";
import { DataTable } from "../components/DataTable";
import { FormGrid, ResourcePage, type FieldDef } from "../components/ResourcePage";
import { Badge, Card, ConfirmButton, Field, Modal, Notice, PageHeader, Spinner, useToast } from "../components/ui";
import { MfaSetup, PasswordForm } from "./Auth";

const SECTIONS: { title: string; note?: string; fields: FieldDef[] }[] = [
  { title: "Company details", fields: [
    { name: "legal_name", label: "Registered (legal) name" }, { name: "trading_name", label: "Trading name" },
    { name: "registration_number", label: "CIPC registration number", placeholder: "2021/123456/07" }, { name: "incorporation_date", label: "Incorporation date (for the CIPC annual return)", type: "date" },
    { name: "physical_address", label: "Physical address", type: "textarea" }, { name: "postal_address", label: "Postal address", type: "textarea" },
    { name: "city", label: "City" }, { name: "postal_code", label: "Postal code" }, { name: "province", label: "Province" }, { name: "country", label: "Country" },
    { name: "phone", label: "Phone" }, { name: "email", label: "Accounts email", type: "email" }, { name: "website", label: "Website" },
    { name: "financial_year_end_month", label: "Financial year ends in", type: "select", numeric: true, options: MONTHS.map((m, i) => ({ value: i + 1, label: m })),
      help: "Can only change before anything is posted" } ] },
  { title: "SARS registrations", fields: [
    { name: "income_tax_number", label: "Income tax reference" }, { name: "vat_registered", label: "Registered for VAT", type: "checkbox" },
    { name: "vat_number", label: "VAT number", placeholder: "4xxxxxxxxx" },
    { name: "vat_category", label: "VAT category (tax period)", type: "select", options: ["A", "B", "C", "D", "E", "F"].map((c) => ({ value: c, label: c })) },
    { name: "vat_credit_note_mode", label: "Credit notes on the VAT201", type: "select", options: [{ value: "SARS", label: "Fields 18/12 (as in the SARS guide)" }, { value: "NET", label: "Net against the original fields" }] },
    { name: "paye_reference", label: "PAYE reference (7xxxxxxxxx)" }, { name: "sdl_reference", label: "SDL reference (Lxxxxxxxxx)" }, { name: "uif_reference", label: "UIF reference (Uxxxxxxxxx)" },
    { name: "has_employees", label: "We have employees (EMP201 deadlines)", type: "checkbox" },
    { name: "sdl_liable", label: "Liable for SDL (payroll over R500 000 a year)", type: "checkbox" },
    { name: "small_business_corporation", label: "Qualifies as a small business corporation (s12E)", type: "checkbox" },
    { name: "assessed_loss_brought_forward", label: "Assessed loss brought forward (R)", type: "money" } ] },
  { title: "POPIA Information Officer", note: "Register the Information Officer on the Information Regulator's eServices portal. By default this is the head of the company (e.g. the CEO).", fields: [
    { name: "information_officer_name", label: "Information Officer" }, { name: "information_officer_email", label: "Email", type: "email" },
    { name: "information_officer_phone", label: "Phone" }, { name: "deputy_information_officer", label: "Deputy Information Officer(s)" } ] },
  { title: "Invoices and statements", fields: [
    { name: "default_bank_account_id", label: "Bank account printed on invoices", type: "bank" },
    { name: "aging_basis", label: "Age debtors by", type: "select", options: [{ value: "invoice_date", label: "Invoice date" }, { value: "due_date", label: "Due date" }] },
    { name: "invoice_terms", label: "Default payment terms text", type: "textarea" }, { name: "invoice_footer", label: "Footer on invoices", type: "textarea" },
    { name: "allow_negative_stock", label: "Allow stock to go negative", type: "checkbox" } ] },
  { title: "Controls and security", note: "Only an administrator can change these.", fields: [
    { name: "segregation_of_duties", label: "Segregation of duties: a different user must post what someone captured", type: "checkbox" },
    { name: "require_mfa", label: "Require two-step verification (MFA) for every user", type: "checkbox" },
    { name: "retention_years", label: "Retention period (years) before personal information may be anonymised", type: "number" } ] },
  { title: "Outgoing email (SMTP)", fields: [
    { name: "smtp_host", label: "Server" }, { name: "smtp_port", label: "Port", type: "number" },
    { name: "smtp_security", label: "Security", type: "select", options: [{ value: "starttls", label: "STARTTLS (587)" }, { value: "ssl", label: "SSL/TLS (465)" }, { value: "none", label: "None (local relay only)" }] },
    { name: "smtp_username", label: "Username" }, { name: "smtp_password", label: "Password (stored encrypted; blank = keep; changing the server, port, security or username clears it)", type: "password" },
    { name: "smtp_from", label: "From address", type: "email" } ] },
];

export function CompanyPage() {
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { data, isLoading } = useQuery({ queryKey: ["company"], queryFn: () => api.get<any>("/company") });
  const { data: meta } = useMeta();
  const [values, setValues] = useState<Record<string, any>>({});
  const [holidays, setHolidays] = useState("");
  useEffect(() => { if (data) { setValues({ ...data, smtp_password: "" }); setHolidays((data.extra_public_holidays ?? []).join(", ")); } }, [data]);
  if (isLoading || !data) return <Spinner />;
  const editable = can("settings:write");
  async function save() {
    const changed: Record<string, any> = {};
    SECTIONS.flatMap((s) => s.fields).forEach((f) => {
      const value = values[f.name];
      if (f.name === "smtp_password") { if (value) changed[f.name] = value; return; }
      if (value !== data[f.name]) changed[f.name] = value === "" ? null : value;
    });
    const list = holidays.split(/[\s,;]+/).filter(Boolean);
    if (list.join() !== (data.extra_public_holidays ?? []).join()) changed.extra_public_holidays = list;
    try { await api.put("/company", changed); toast.success("Settings saved"); queryClient.invalidateQueries({ queryKey: ["company"] }); queryClient.invalidateQueries({ queryKey: ["meta"] }); }
    catch (e) { toast.error(e); }
  }
  return (
    <div className="space-y-4">
      <PageHeader title="Company settings" subtitle="These details appear on tax invoices, payslips and statements, and drive VAT periods and SARS deadlines."
        actions={editable && <button className="btn-primary" onClick={save}>Save settings</button>} />
      {data.vat_lock_date && <Notice>VAT has been submitted up to {data.vat_lock_date}; VAT entries cannot be dated on or before that day.</Notice>}
      {SECTIONS.map((section) => (
        <Card key={section.title} title={section.title}>
          {section.note && <p className="mb-3 text-xs text-slate-500">{section.note}</p>}
          <fieldset disabled={!editable}><FormGrid fields={section.fields} values={values} onChange={(n, v) => setValues((s) => ({ ...s, [n]: v }))} /></fieldset>
        </Card>
      ))}
      <Card title="Public holidays">
        <p className="mb-2 text-sm text-slate-600">South African statutory holidays (with the Sunday rule) are built in. Add once-off holidays such as election days (YYYY-MM-DD, comma-separated):</p>
        <input className="input" value={holidays} disabled={!editable} onChange={(e) => setHolidays(e.target.value)} placeholder="2029-05-08" />
        <div className="mt-3 grid grid-cols-1 gap-1 text-xs text-slate-600 sm:grid-cols-2 lg:grid-cols-3">{(meta?.public_holidays ?? []).map((h: any) => <span key={h.date}>{h.date} {h.name}</span>)}</div>
      </Card>
    </div>
  );
}

export function UsersPage() {
  const { me } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const roles = useQuery({ queryKey: ["roles"], queryFn: () => api.get<any[]>("/roles") });
  const [reset, setReset] = useState<any>(null);
  const roleOptions = (roles.data ?? []).map((r) => ({ value: r.key, label: r.label }));
  const action = async (path: string, message: string) => { try { await api.post(path); toast.success(message); queryClient.invalidateQueries({ queryKey: ["users"] }); } catch (e) { toast.error(e); } };
  return (
    <>
      <ResourcePage<any> title="Users and roles" subtitle="Give each person their own account with the least access they need. New users get a temporary password and must change it at first sign-in."
        queryKey={["users"]} list={() => api.get("/users")}
        columns={[{ key: "full_name", label: "Name" }, { key: "email", label: "Email" }, { key: "role", label: "Role", render: (r) => roleOptions.find((o) => o.value === r.role)?.label ?? r.role },
          { key: "mfa_enabled", label: "MFA", type: "bool" }, { key: "last_login_at", label: "Last sign-in", render: (r) => fmtDateTime(r.last_login_at) },
          { key: "is_active", label: "Status", render: (r) => <Badge value={!r.is_active ? "CLOSED" : r.locked_until && new Date(r.locked_until) > new Date() ? "OVERDUE" : "ACTIVE"}
            label={!r.is_active ? "inactive" : r.locked_until && new Date(r.locked_until) > new Date() ? "locked" : "active"} /> }]}
        fields={[{ name: "email", label: "Email", type: "email", createOnly: true }, { name: "full_name", label: "Full name" },
          { name: "role", label: "Role", type: "select", options: roleOptions }, { name: "temporary_password", label: "Temporary password", type: "password", createOnly: true,
            help: "12+ characters; give it to the person securely" }, { name: "is_active", label: "Active", type: "checkbox" }]}
        defaults={{ role: "bookkeeper" }} toForm={(r) => ({ full_name: r.full_name, role: r.role, is_active: r.is_active })}
        create={(p) => api.post("/users", { email: p.email, full_name: p.full_name, role: p.role, temporary_password: p.temporary_password })}
        update={(r, p) => api.patch(`/users/${r.id}`, { full_name: p.full_name, role: p.role, is_active: p.is_active })}
        writePermission="users:manage"
        rowActions={(r) => r.id !== me?.id && <>
          <button className="btn-ghost btn-sm" onClick={() => setReset({ user: r, password: "" })}>Reset password</button>
          {r.mfa_enabled && <ConfirmButton label="Reset MFA" className="btn-ghost btn-sm" title={`Reset MFA for ${r.email}?`} message="They will set up their authenticator again at next sign-in."
            onConfirm={() => action(`/users/${r.id}/reset-mfa`, "MFA reset")} />}
          {r.locked_until && <button className="btn-ghost btn-sm" onClick={() => action(`/users/${r.id}/unlock`, "Unlocked")}>Unlock</button>}</>}>
        <Card title="What each role can do" className="mb-4"><div className="grid gap-3 text-sm md:grid-cols-2 lg:grid-cols-3">
          {(roles.data ?? []).map((r) => <div key={r.key}><b>{r.label}</b><p className="text-xs text-slate-600">{r.description}</p></div>)}</div></Card>
      </ResourcePage>
      <Modal title={`Reset password for ${reset?.user?.email ?? ""}`} open={!!reset} onClose={() => setReset(null)} footer={<>
        <button className="btn-secondary" onClick={() => setReset(null)}>Cancel</button>
        <button className="btn-primary" onClick={async () => { try { await api.post(`/users/${reset.user.id}/reset-password`, { temporary_password: reset.password }); toast.success("Password reset; their sessions were signed out"); setReset(null); } catch (e) { toast.error(e); } }}>Reset</button></>}>
        {reset && <Field label="Temporary password" help="They must choose a new one at sign-in."><input className="input" type="password" value={reset.password} onChange={(e) => setReset({ ...reset, password: e.target.value })} /></Field>}
      </Modal>
    </>
  );
}

export function AuditPage() {
  const toast = useToast();
  const [q, setQ] = useState("");
  const [entity, setEntity] = useState("");
  const params = { q, entity_type: entity, limit: 300 };
  const { data, isLoading } = useQuery({ queryKey: ["audit", params], queryFn: () => api.get<{ items: any[]; total: number }>(`/audit${qs(params)}`) });
  const [verify, setVerify] = useState<any>(null);
  return (
    <div>
      <PageHeader title="Audit trail" subtitle="Every sign-in, change and posting, in a hash chain: altering or deleting an old entry breaks the chain and shows up here."
        actions={<>
          <button className="btn-secondary" onClick={() => downloadFile(`/audit${qs({ ...params, format: "csv" })}`)}>CSV</button>
          <button className="btn-primary" onClick={async () => { try { setVerify(await api.get("/audit/verify")); } catch (e) { toast.error(e); } }}>Verify integrity</button></>} />
      {verify && <div className="mb-3"><Notice kind={verify.ok ? "success" : "danger"}>{verify.ok ? `Intact: all ${verify.entries} entries verified.`
        : `Broken at entry ${verify.broken_at}: ${verify.reason}. Investigate and report as a security compromise if needed.`}</Notice></div>}
      <div className="mb-3 flex flex-wrap gap-2">
        <input className="input w-64" placeholder="Search summary or user" value={q} onChange={(e) => setQ(e.target.value)} />
        <input className="input w-48" placeholder="Record type (e.g. document)" value={entity} onChange={(e) => setEntity(e.target.value)} />
      </div>
      <Card bodyClass="">{isLoading ? <Spinner /> : <DataTable dense rows={data?.items ?? []} columns={[
        { key: "id", label: "#", type: "number", render: (r) => r.id }, { key: "at", label: "When (SAST)", className: "whitespace-nowrap", render: (r) => fmtDateTime(r.at) },
        { key: "user_email", label: "User" }, { key: "ip", label: "IP" }, { key: "action", label: "Action" },
        { key: "entity_type", label: "Record" }, { key: "entity_id", label: "Id" }, { key: "summary", label: "Summary" }]} />}</Card>
      {data && <p className="mt-2 text-xs text-slate-500">{data.total} entries in total.</p>}
    </div>
  );
}

export function AccountPage() {
  const { me } = useAuth();
  return (
    <div className="space-y-4">
      <PageHeader title="My account" subtitle={`${me?.full_name} · ${me?.email} · ${me?.role_label}`} />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Change password"><PasswordForm /></Card>
        <Card title="Two-step verification (MFA)"><MfaSetup embedded /></Card>
      </div>
      <Card title="Your permissions"><div className="flex flex-wrap gap-1">{me?.permissions.map((p) => <span key={p} className="badge bg-slate-100 text-slate-700">{p}</span>)}</div></Card>
    </div>
  );
}

