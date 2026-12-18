import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, downloadFile } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDate, fmtDateTime, today } from "../lib/format";
import { DataTable } from "../components/DataTable";
import { ResourcePage } from "../components/ResourcePage";
import { Badge, Card, ConfirmButton, Notice, PageHeader, Tabs } from "../components/ui";

export function PrivacyPage() {
  const [tab, setTab] = useState("requests");
  return (
    <div>
      <PageHeader title="POPIA (Protection of Personal Information Act)" subtitle="Registers and tools for the Information Officer: data subject requests (s23-25), security compromises (s22) and retention (s14)." />
      <Tabs active={tab} onChange={setTab} tabs={[{ key: "requests", label: "Data subject requests" }, { key: "incidents", label: "Security compromises" },
        { key: "retention", label: "Retention and anonymisation" }]} />
      {tab === "requests" && <Requests />}
      {tab === "incidents" && <Incidents />}
      {tab === "retention" && <Retention />}
    </div>
  );
}

function Requests() {
  return (
    <ResourcePage<any> title="Requests" subtitle="Log every request to see, correct or delete personal information. Answer within 30 days (PAIA timelines)."
      queryKey={["privacy-requests"]} list={() => api.get("/privacy/requests")}
      columns={[{ key: "received_date", label: "Received", type: "date" }, { key: "request_type", label: "Type" }, { key: "requester_name", label: "Requester" },
        { key: "subject_type", label: "About a" }, { key: "due_date", label: "Due", type: "date" }, { key: "identity_verified", label: "ID verified", type: "bool" },
        { key: "status", label: "Status", render: (r) => <Badge value={r.status !== "COMPLETED" && r.status !== "REFUSED" && r.due_date < today() ? "OVERDUE" : r.status} /> }]}
      fields={[
        { name: "request_type", label: "Request", type: "select", options: [{ value: "ACCESS", label: "Access (s23)" }, { value: "CORRECTION", label: "Correction (s24)" },
          { value: "DELETION", label: "Deletion / destruction (s24)" }, { value: "OBJECTION", label: "Objection to processing (s11(3))" }] },
        { name: "subject_type", label: "Person is a", type: "select", options: ["customer", "supplier", "employee", "user", "other"].map((v) => ({ value: v, label: v })) },
        { name: "subject_id", label: "Record id (if known)", type: "number" }, { name: "requester_name", label: "Requester name" },
        { name: "requester_contact", label: "Requester contact" }, { name: "received_date", label: "Received", type: "date" },
        { name: "due_date", label: "Due (blank = 30 days)", type: "date" },
        { name: "status", label: "Status", type: "select", options: ["OPEN", "IN_PROGRESS", "COMPLETED", "REFUSED"].map((v) => ({ value: v, label: v.toLowerCase().replace("_", " ") })) },
        { name: "identity_verified", label: "Requester's identity verified", type: "checkbox" }, { name: "response_notes", label: "What was done", type: "textarea" }]}
      defaults={{ request_type: "ACCESS", subject_type: "customer", received_date: today(), status: "OPEN" }}
      create={(p) => api.post("/privacy/requests", p)} update={(r, p) => api.put(`/privacy/requests/${r.id}`, p)} writePermission="privacy:write" />
  );
}

function Incidents() {
  return (
    <ResourcePage<any> title="Security compromises" subtitle="Where there are reasonable grounds to believe personal information was accessed by an unauthorised person, notify the Information Regulator (eServices portal) and the people affected as soon as reasonably possible (s22)."
      queryKey={["privacy-incidents"]} list={() => api.get("/privacy/incidents")}
      columns={[{ key: "discovered_at", label: "Discovered", render: (r) => fmtDateTime(r.discovered_at) }, { key: "title", label: "Incident" },
        { key: "severity", label: "Severity", type: "badge" }, { key: "subjects_affected", label: "People affected" },
        { key: "regulator_notified_on", label: "Regulator told", type: "date" }, { key: "subjects_notified_on", label: "People told", type: "date" },
        { key: "status", label: "Status", type: "badge" }]}
      fields={[{ name: "title", label: "Title" }, { name: "discovered_at", label: "Discovered", type: "datetime" },
        { name: "severity", label: "Severity", type: "select", options: ["LOW", "MEDIUM", "HIGH", "CRITICAL"].map((v) => ({ value: v, label: v.toLowerCase() })) },
        { name: "status", label: "Status", type: "select", options: ["OPEN", "CONTAINED", "CLOSED"].map((v) => ({ value: v, label: v.toLowerCase() })) },
        { name: "description", label: "What happened", type: "textarea" }, { name: "data_affected", label: "Personal information affected", type: "textarea" },
        { name: "subjects_affected", label: "Number of people affected", type: "number" },
        { name: "regulator_notified_on", label: "Information Regulator notified on", type: "date" }, { name: "regulator_reference", label: "Regulator reference" },
        { name: "subjects_notified_on", label: "People notified on", type: "date" }, { name: "remediation", label: "Containment and remediation", type: "textarea" }]}
      defaults={{ severity: "MEDIUM", status: "OPEN", discovered_at: new Date().toISOString().slice(0, 16) }}
      toForm={(r) => ({ ...r, discovered_at: r.discovered_at?.slice(0, 16) })}
      create={(p) => api.post("/privacy/incidents", p)} update={(r, p) => api.put(`/privacy/incidents/${r.id}`, p)} writePermission="privacy:write" />
  );
}

function Retention() {
  const { can } = useAuth();
  const queryClient = useQueryClient();
  const { data = [] } = useQuery({ queryKey: ["retention"], queryFn: () => api.get<any[]>("/privacy/retention") });
  return (
    <div className="space-y-3">
      <Notice>Financial records must be kept for the statutory periods: five years from the relevant tax return (Tax Administration Act s29)
        and seven years for company records (Companies Act s24). After the company's retention period has passed since the last activity,
        personal details can be anonymised; amounts and document numbers stay so the books still balance.</Notice>
      <Card bodyClass=""><DataTable rows={data} rowKey={(r) => `${r.subject_type}${r.id}`} empty="No inactive customers, suppliers or employees." columns={[
        { key: "subject_type", label: "Type" }, { key: "name", label: "Name" }, { key: "last_activity", label: "Last activity", type: "date" },
        { key: "retain_until", label: "Keep until", type: "date" }, { key: "eligible", label: "Can anonymise", render: (r) => r.eligible ? <Badge value="ACTIVE" label="yes" /> : "" },
        { key: "_a", label: "", sortable: false, render: (r) => can("privacy:write") && <div className="flex justify-end gap-1">
          <button className="btn-ghost btn-sm" onClick={() => downloadFile(`/privacy/subjects/${r.subject_type}/${r.id}/export`)}>Export</button>
          {r.eligible && <ConfirmButton label="Anonymise" className="btn-danger btn-sm" title={`Anonymise ${r.name}?`} needReason reasonLabel="Reason (recorded in the audit trail)"
            message="Names, contact, ID and bank details are removed permanently. This cannot be undone."
            onConfirm={async (reason) => { await api.post(`/privacy/subjects/${r.subject_type}/${r.id}/anonymise`, { reason }); queryClient.invalidateQueries({ queryKey: ["retention"] }); }} />}
        </div> }]} /></Card>
      <p className="text-xs text-slate-500">Last checked {fmtDate(today())}.</p>
    </div>
  );
}
