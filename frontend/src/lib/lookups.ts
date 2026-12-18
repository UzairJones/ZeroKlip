// Cached reference data used by pickers across the app.
import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import { useAuth } from "./auth";

export type Account = { id: number; code: string; name: string; account_type: string; sub_type: string; is_active: boolean;
  is_system: boolean; system_key: string | null; default_tax_code_id: number | null; balance?: string | null;
  description: string | null; tax_non_deductible: boolean };
export type TaxCode = { id: number; code: string; name: string; rate: string; direction: "OUTPUT" | "INPUT";
  vat201_field: string | null; tax_only: boolean; claimable: boolean; is_active: boolean; description: string | null; is_system: boolean };
export type Party = { id: number; code: string; name: string; currency_code: string; payment_terms_days: number;
  default_tax_code_id: number | null; default_account_id?: number | null; is_active: boolean; balance: string;
  email: string | null; vat_number: string | null };
export type Item = { id: number; code: string; name: string; item_type: string; unit: string; sales_price: string;
  purchase_price: string; income_account_id: number | null; expense_account_id: number | null;
  sales_tax_code_id: number | null; purchase_tax_code_id: number | null; quantity_on_hand: string; average_cost: string;
  is_active: boolean; description: string | null; reorder_level: string | null };
export type Bank = { id: number; name: string; account_type: string };

const STALE = 60_000;

export function useAccounts(includeInactive = false) {
  const { can } = useAuth();
  return useQuery({ queryKey: ["accounts", includeInactive], enabled: can("ledger:read"), staleTime: STALE,
    queryFn: () => api.get<Account[]>(`/accounts?include_inactive=${includeInactive}`) });
}
export function useTaxCodes() {
  return useQuery({ queryKey: ["tax-codes"], staleTime: STALE, queryFn: () => api.get<TaxCode[]>("/tax-codes") });
}
export function useCustomers() {
  const { can } = useAuth();
  return useQuery({ queryKey: ["customers"], enabled: can("sales:read"), staleTime: STALE,
    queryFn: () => api.get<Party[]>("/customers") });
}
export function useSuppliers() {
  const { can } = useAuth();
  return useQuery({ queryKey: ["suppliers"], enabled: can("purchases:read"), staleTime: STALE,
    queryFn: () => api.get<Party[]>("/suppliers") });
}
export function useItems() {
  const { can } = useAuth();
  return useQuery({ queryKey: ["items"], enabled: can("inventory:read") || can("sales:read"), staleTime: STALE,
    queryFn: () => api.get<Item[]>("/items").catch(() => [] as Item[]) });
}
export function useBanks() {
  return useQuery({ queryKey: ["bank-options"], staleTime: STALE, queryFn: () => api.get<Bank[]>("/banking/accounts/options") });
}
export function useCostCentres() {
  return useQuery({ queryKey: ["cost-centres"], staleTime: STALE,
    queryFn: () => api.get<{ id: number; code: string; name: string; is_active: boolean }[]>("/cost-centres") });
}
export function useCurrencies() {
  return useQuery({ queryKey: ["currencies"], staleTime: STALE,
    queryFn: () => api.get<{ code: string; name: string; symbol: string; is_active: boolean; latest_rate: string | null;
      latest_rate_date: string | null }[]>("/currencies") });
}
export function useFiscalYears() {
  const { can } = useAuth();
  return useQuery({ queryKey: ["fiscal-years"], enabled: can("ledger:read") || can("tax:read") || can("budgets:read"),
    staleTime: STALE, queryFn: () => api.get<{ id: number; name: string; start_date: string; end_date: string;
      is_closed: boolean; periods: { id: number; number: number; start_date: string; end_date: string; is_locked: boolean }[] }[]>("/fiscal-years") });
}
export function useMeta() {
  return useQuery({ queryKey: ["meta"], staleTime: 300_000, queryFn: () => api.get<any>("/meta") });
}

export const SUB_TYPE_LABELS: Record<string, string> = {
  BANK: "Bank and cash", RECEIVABLE: "Trade receivables", INVENTORY: "Inventory", CURRENT_ASSET: "Other current asset",
  TAX_ASSET: "Tax receivable", LOAN_RECEIVABLE: "Loan receivable", FIXED_ASSET: "Property, plant and equipment",
  ACCUMULATED_DEPRECIATION: "Accumulated depreciation", NON_CURRENT_ASSET: "Other non-current asset",
  PAYABLE: "Trade payables", CREDIT_CARD: "Credit card", CURRENT_LIABILITY: "Other current liability",
  PAYROLL_LIABILITY: "Payroll liability", VAT: "VAT", TAX_LIABILITY: "Tax payable", NON_CURRENT_LIABILITY: "Long-term liability",
  SHARE_CAPITAL: "Share capital", RETAINED_EARNINGS: "Retained earnings", OTHER_EQUITY: "Other equity", DIVIDENDS: "Dividends",
  SALES: "Revenue", OTHER_INCOME: "Other income", COST_OF_SALES: "Cost of sales", OPERATING_EXPENSE: "Operating expense",
  DEPRECIATION: "Depreciation", FINANCE_COST: "Finance cost", INCOME_TAX: "Income tax",
};
