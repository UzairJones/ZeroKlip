import { type ReactNode, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../lib/auth";
import type { Account } from "../lib/lookups";
import { DataTable, type Column } from "./DataTable";
import { AccountPicker, BankPicker, TaxCodePicker } from "./pickers";
import { Card, Checkbox, Field, Modal, PageHeader, Select, Spinner, useToast } from "./ui";

export type FieldDef = {
  name: string;
  label: string;
  type?: "text" | "number" | "money" | "date" | "datetime" | "textarea" | "select" | "checkbox" | "email" | "password"
    | "account" | "taxcode" | "bank";
  options?: { value: string | number; label: string }[];
  help?: ReactNode;
  placeholder?: string;
  createOnly?: boolean;
  readOnlyOnEdit?: boolean;
  direction?: "OUTPUT" | "INPUT";
  accountFilter?: (account: Account) => boolean;
  wide?: boolean;
  visible?: (values: Record<string, any>) => boolean;
  numeric?: boolean; // select whose value is a number
};

export function FormGrid({ fields, values, onChange, editing = false }: {
  fields: FieldDef[]; values: Record<string, any>; onChange: (name: string, value: any) => void; editing?: boolean;
}) {
  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      {fields.filter((f) => !(f.createOnly && editing) && (!f.visible || f.visible(values))).map((f) => {
        const disabled = editing && f.readOnlyOnEdit;
        const value = values[f.name];
        const wide = f.wide || f.type === "textarea";
        if (f.type === "checkbox") {
          return <div key={f.name} className={wide ? "sm:col-span-2" : ""}>
            <Checkbox checked={!!value} onChange={(v) => onChange(f.name, v)} label={f.label} help={f.help} /></div>;
        }
        let control: ReactNode;
        switch (f.type) {
          case "textarea":
            control = <textarea className="input min-h-[70px]" value={value ?? ""} disabled={disabled}
              onChange={(e) => onChange(f.name, e.target.value)} placeholder={f.placeholder} />;
            break;
          case "select":
            control = <Select value={value} disabled={disabled} options={f.options ?? []} placeholder={f.placeholder ?? ""}
              onChange={(v) => onChange(f.name, v === "" ? null : f.numeric ? Number(v) : v)} />;
            break;
          case "account":
            control = <AccountPicker value={value} disabled={disabled} filter={f.accountFilter} onChange={(v) => onChange(f.name, v)} />;
            break;
          case "taxcode":
            control = <TaxCodePicker value={value} disabled={disabled} direction={f.direction} onChange={(v) => onChange(f.name, v)} />;
            break;
          case "bank":
            control = <BankPicker value={value} disabled={disabled} onChange={(v) => onChange(f.name, v)} />;
            break;
          default:
            control = <input className={`input ${f.type === "money" || f.type === "number" ? "text-right" : ""}`}
              type={f.type === "money" || f.type === "number" ? "text" : f.type === "datetime" ? "datetime-local" : f.type ?? "text"}
              inputMode={f.type === "money" || f.type === "number" ? "decimal" : undefined}
              value={value ?? ""} disabled={disabled} placeholder={f.placeholder}
              onChange={(e) => onChange(f.name, e.target.value)} />;
        }
        return <Field key={f.name} label={f.label} help={f.help} className={wide ? "sm:col-span-2" : ""}>{control}</Field>;
      })}
    </div>
  );
}

/** Turn form strings into an API payload: "" -> null, ints to numbers. */
export function payloadFrom(fields: FieldDef[], values: Record<string, any>, editing: boolean) {
  const payload: Record<string, any> = {};
  for (const f of fields) {
    if (f.createOnly && editing) continue;
    if (!(f.name in values)) continue;
    let value = values[f.name];
    if (typeof value === "string") value = value.trim();
    if (value === "") value = null;
    if (f.type === "number" && value !== null) value = Number(value);
    if (f.type === "money" && value !== null) value = String(value).replace(/\s/g, "");
    if (f.type === "datetime" && value) value = new Date(value).toISOString();
    payload[f.name] = value;
  }
  return payload;
}

export function ResourcePage<T extends { id?: number | string }>({ title, subtitle, queryKey, list, columns, fields,
  create, update, remove, writePermission, defaults = {}, toForm, rowActions, headerActions, search, onRowOpen,
  createLabel = "Add", children }: {
  title: string; subtitle?: ReactNode; queryKey: unknown[]; list: () => Promise<T[]>; columns: Column<T>[];
  fields: FieldDef[]; create?: (payload: any) => Promise<unknown>; update?: (row: T, payload: any) => Promise<unknown>;
  remove?: (row: T) => Promise<unknown>; writePermission?: string; defaults?: Record<string, any>;
  toForm?: (row: T) => Record<string, any>; rowActions?: (row: T) => ReactNode; headerActions?: ReactNode;
  search?: (row: T, query: string) => boolean; onRowOpen?: (row: T) => void; createLabel?: string; children?: ReactNode;
}) {
  const { can } = useAuth();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { data, isLoading, error } = useQuery({ queryKey, queryFn: list });
  const [editing, setEditing] = useState<T | null>(null);
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<Record<string, any>>({});
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const writable = !writePermission || can(writePermission);

  const rows = useMemo(() => {
    const all = data ?? [];
    if (!query || !search) return all;
    return all.filter((r) => search(r, query.toLowerCase()));
  }, [data, query, search]);

  function startCreate() {
    setEditing(null);
    setValues({ ...defaults });
    setOpen(true);
  }

  function startEdit(row: T) {
    if (onRowOpen) return onRowOpen(row);
    if (!update || !writable) return;
    setEditing(row);
    setValues(toForm ? toForm(row) : { ...(row as any) });
    setOpen(true);
  }

  async function save() {
    setBusy(true);
    try {
      const payload = payloadFrom(fields, values, !!editing);
      if (editing && update) await update(editing, payload);
      else if (create) await create(payload);
      toast.success(editing ? "Saved" : "Added");
      setOpen(false);
      await queryClient.invalidateQueries({ queryKey });
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  }

  async function doRemove() {
    if (!editing || !remove) return;
    if (!window.confirm("Delete this record?")) return;
    setBusy(true);
    try {
      await remove(editing);
      toast.success("Deleted");
      setOpen(false);
      await queryClient.invalidateQueries({ queryKey });
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  }

  const allColumns: Column<T>[] = rowActions ? [...columns, { key: "_actions", label: "", sortable: false,
    render: (row) => <div className="flex justify-end gap-1" onClick={(e) => e.stopPropagation()}>{rowActions(row)}</div> }] : columns;

  return (
    <div>
      <PageHeader title={title} subtitle={subtitle} actions={<>
        {search && <input className="input w-56" placeholder="Search..." value={query} onChange={(e) => setQuery(e.target.value)} />}
        {headerActions}
        {create && writable && <button className="btn-primary" onClick={startCreate}>{createLabel}</button>}
      </>} />
      {children}
      <Card bodyClass="">
        {isLoading ? <Spinner /> : error ? <div className="p-4 text-sm text-red-700">{String((error as Error).message)}</div>
          : <DataTable rows={rows} columns={allColumns} onRowClick={(update && writable) || onRowOpen ? startEdit : undefined} />}
      </Card>
      <Modal title={editing ? `Edit ${title.replace(/s$/, "").toLowerCase()}` : `${createLabel} ${title.replace(/s$/, "").toLowerCase()}`}
        open={open} onClose={() => setOpen(false)} wide={fields.length > 10}
        footer={<>
          {editing && remove && <button className="btn-danger mr-auto" disabled={busy} onClick={doRemove}>Delete</button>}
          <button className="btn-secondary" onClick={() => setOpen(false)}>Cancel</button>
          <button className="btn-primary" disabled={busy} onClick={save}>{busy ? "Saving..." : "Save"}</button>
        </>}>
        <FormGrid fields={fields} values={values} editing={!!editing}
          onChange={(name, value) => setValues((v) => ({ ...v, [name]: value }))} />
      </Modal>
    </div>
  );
}
