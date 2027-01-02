import { Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Spinner } from "./components/ui";
import { useAuth } from "./lib/auth";
import { ForcePasswordChange, Login, MfaSetup, MfaVerify } from "./pages/Auth";
import { Dashboard } from "./pages/Dashboard";
import { PartyDetail, PartyList } from "./pages/Parties";
import { DocumentList, DocumentPage } from "./pages/Documents";
import { PaymentList, PaymentPage } from "./pages/Payments";
import { RecurringPage } from "./pages/Recurring";
import { BankAccountsPage, CashbookPage, ReconcilePage, RulesPage, StatementsPage } from "./pages/Banking";
import { AccountsPage, BudgetsPage, CostCentresPage, CurrenciesPage, JournalsPage, LedgerPage, PeriodsPage,
  RevaluationPage } from "./pages/Accounting";
import { ItemsPage } from "./pages/Inventory";
import { AssetCategoriesPage, AssetsPage, DepreciationPage } from "./pages/Assets";
import { LoansPage } from "./pages/Loans";
import { EmployeesPage, Irp5Page, PayItemsPage, PayrollRunPage, PayrollRunsPage } from "./pages/Payroll";
import { CalendarPage, IncomeTaxPage, TaxCodesPage, VatPage } from "./pages/Tax";
import { ReportsPage } from "./pages/Reports";
import { PrivacyPage } from "./pages/Privacy";
import { AccountPage, AuditPage, CompanyPage, UsersPage } from "./pages/Settings";
import { GuidesPage } from "./pages/Guides";
import { PhonePage } from "./pages/Phone";
import { phone } from "./lib/phone";

export default function App() {
  const { me, loading } = useAuth();
  if (loading) return <Spinner label="Starting..." />;
  if (!me) return <Login />;
  if (me.mfa_pending) return <MfaVerify />;
  if (me.must_change_password) return <ForcePasswordChange />;
  if (me.mfa_setup_required) return <MfaSetup />;
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<Dashboard />} />
        <Route path="/sales/customers" element={<PartyList kind="customer" />} />
        <Route path="/sales/customers/:id" element={<PartyDetail kind="customer" />} />
        <Route path="/purchases/suppliers" element={<PartyList kind="supplier" />} />
        <Route path="/purchases/suppliers/:id" element={<PartyDetail kind="supplier" />} />
        <Route path="/sales/quotes" element={<DocumentList module="sales" docType="QUOTE" />} />
        <Route path="/sales/invoices" element={<DocumentList module="sales" docType="INVOICE" />} />
        <Route path="/sales/credit-notes" element={<DocumentList module="sales" docType="CREDIT_NOTE" />} />
        <Route path="/sales/write-offs" element={<DocumentList module="sales" docType="WRITE_OFF" />} />
        <Route path="/purchases/orders" element={<DocumentList module="purchases" docType="PURCHASE_ORDER" />} />
        <Route path="/purchases/invoices" element={<DocumentList module="purchases" docType="SUPPLIER_INVOICE" />} />
        <Route path="/purchases/credit-notes" element={<DocumentList module="purchases" docType="SUPPLIER_CREDIT_NOTE" />} />
        <Route path="/:module/documents/:id" element={<DocumentPage />} />
        <Route path="/sales/receipts" element={<PaymentList module="sales" />} />
        <Route path="/purchases/payments" element={<PaymentList module="purchases" />} />
        <Route path="/:module/payments/:id" element={<PaymentPage />} />
        <Route path="/sales/recurring" element={<RecurringPage />} />
        <Route path="/banking/accounts" element={<BankAccountsPage />} />
        <Route path="/banking/cashbook" element={<CashbookPage />} />
        <Route path="/banking/statements" element={<StatementsPage />} />
        <Route path="/banking/reconcile" element={<ReconcilePage />} />
        <Route path="/banking/rules" element={<RulesPage />} />
        <Route path="/inventory/items" element={<ItemsPage />} />
        <Route path="/accounting/accounts" element={<AccountsPage />} />
        <Route path="/accounting/journals" element={<JournalsPage />} />
        <Route path="/accounting/ledger" element={<LedgerPage />} />
        <Route path="/accounting/budgets" element={<BudgetsPage />} />
        <Route path="/accounting/periods" element={<PeriodsPage />} />
        <Route path="/accounting/currencies" element={<CurrenciesPage />} />
        <Route path="/accounting/revaluation" element={<RevaluationPage />} />
        <Route path="/accounting/cost-centres" element={<CostCentresPage />} />
        <Route path="/assets" element={<AssetsPage />} />
        <Route path="/assets/depreciation" element={<DepreciationPage />} />
        <Route path="/assets/categories" element={<AssetCategoriesPage />} />
        <Route path="/loans" element={<LoansPage />} />
        <Route path="/payroll/employees" element={<EmployeesPage />} />
        <Route path="/payroll/runs" element={<PayrollRunsPage />} />
        <Route path="/payroll/runs/:id" element={<PayrollRunPage />} />
        <Route path="/payroll/irp5" element={<Irp5Page />} />
        <Route path="/payroll/pay-items" element={<PayItemsPage />} />
        <Route path="/tax/vat" element={<VatPage />} />
        <Route path="/tax/income-tax" element={<IncomeTaxPage />} />
        <Route path="/tax/calendar" element={<CalendarPage />} />
        <Route path="/tax/codes" element={<TaxCodesPage />} />
        <Route path="/reports" element={<ReportsPage />} />
        <Route path="/reports/:key" element={<ReportsPage />} />
        <Route path="/privacy" element={<PrivacyPage />} />
        <Route path="/settings/company" element={<CompanyPage />} />
        <Route path="/settings/users" element={<UsersPage />} />
        <Route path="/settings/audit" element={<AuditPage />} />
        <Route path="/account" element={<AccountPage />} />
        {phone && <Route path="/phone" element={<PhonePage />} />}
        <Route path="/guides" element={<GuidesPage />} />
        <Route path="/guides/:slug" element={<GuidesPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
