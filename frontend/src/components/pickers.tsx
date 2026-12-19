import { useMemo } from "react";
import { type Account, useAccounts, useBanks, useCostCentres, useCustomers, useItems, useSuppliers, useTaxCodes } from "../lib/lookups";

type Base = { value: number | string | null | undefined; onChange: (value: number | null) => void; className?: string;
  placeholder?: string; disabled?: boolean };

function toId(value: string): number | null {
  return value === "" ? null : Number(value);
}

export function AccountPicker({ value, onChange, className = "input", placeholder = "Choose an account", disabled,
  filter }: Base & { filter?: (account: Account) => boolean }) {
  const { data = [] } = useAccounts();
  const groups = useMemo(() => {
    const list = data.filter((a) => a.is_active && (!filter || filter(a)));
    const order = ["ASSET", "LIABILITY", "EQUITY", "INCOME", "EXPENSE"];
    return order.map((type) => ({ type, accounts: list.filter((a) => a.account_type === type) })).filter((g) => g.accounts.length);
  }, [data, filter]);
  return (
    <select aria-label={"Account"} className={className} value={value ?? ""} onChange={(e) => onChange(toId(e.target.value))} disabled={disabled}>
      <option value="">{placeholder}</option>
      {groups.map((g) => (
        <optgroup key={g.type} label={g.type.charAt(0) + g.type.slice(1).toLowerCase()}>
          {g.accounts.map((a) => <option key={a.id} value={a.id}>{a.code} {a.name}</option>)}
        </optgroup>
      ))}
    </select>
  );
}

export function TaxCodePicker({ value, onChange, className = "input", direction, disabled, placeholder = "No VAT" }:
  Base & { direction?: "OUTPUT" | "INPUT" }) {
  const { data = [] } = useTaxCodes();
  const codes = data.filter((t) => !direction || t.direction === direction);
  return (
    <select aria-label={"VAT code"} className={className} value={value ?? ""} onChange={(e) => onChange(toId(e.target.value))} disabled={disabled}
      title={codes.find((c) => c.id === Number(value))?.description ?? ""}>
      <option value="">{placeholder}</option>
      {codes.map((t) => <option key={t.id} value={t.id}>{t.code} - {t.name}</option>)}
    </select>
  );
}

export function PartyPicker({ kind, value, onChange, className = "input", disabled }: Base & { kind: "customer" | "supplier" }) {
  const customers = useCustomers();
  const suppliers = useSuppliers();
  const list = (kind === "customer" ? customers.data : suppliers.data) ?? [];
  return (
    <select aria-label={kind === "customer" ? "Customer" : "Supplier"} className={className} value={value ?? ""} onChange={(e) => onChange(toId(e.target.value))} disabled={disabled}>
      <option value="">Choose a {kind}</option>
      {list.filter((p) => p.is_active || p.id === Number(value)).map((p) => (
        <option key={p.id} value={p.id}>{p.name} ({p.code}){p.currency_code !== "ZAR" ? ` - ${p.currency_code}` : ""}</option>
      ))}
    </select>
  );
}

export function BankPicker({ value, onChange, className = "input", disabled, placeholder = "Choose a bank account" }: Base) {
  const { data = [] } = useBanks();
  return (
    <select aria-label={"Bank account"} className={className} value={value ?? ""} onChange={(e) => onChange(toId(e.target.value))} disabled={disabled}>
      <option value="">{placeholder}</option>
      {data.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
    </select>
  );
}

export function ItemPicker({ value, onChange, className = "input", disabled }: Base) {
  const { data = [] } = useItems();
  return (
    <select aria-label={"Item"} className={className} value={value ?? ""} onChange={(e) => onChange(toId(e.target.value))} disabled={disabled}>
      <option value="">(no item)</option>
      {data.filter((i) => i.is_active).map((i) => <option key={i.id} value={i.id}>{i.code} - {i.name}</option>)}
    </select>
  );
}

export function CostCentrePicker({ value, onChange, className = "input", disabled }: Base) {
  const { data = [] } = useCostCentres();
  if (!data.length) return null;
  return (
    <select aria-label={"Cost centre"} className={className} value={value ?? ""} onChange={(e) => onChange(toId(e.target.value))} disabled={disabled}>
      <option value="">(no cost centre)</option>
      {data.filter((c) => c.is_active).map((c) => <option key={c.id} value={c.id}>{c.code} {c.name}</option>)}
    </select>
  );
}

export function useAccountName() {
  const { data = [] } = useAccounts(true);
  return (id: number | null | undefined) => {
    const account = data.find((a) => a.id === id);
    return account ? `${account.code} ${account.name}` : "";
  };
}
