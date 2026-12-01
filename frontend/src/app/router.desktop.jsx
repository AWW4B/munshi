// The desktop app: the whole POS. The website uses router.web.jsx.
import { Suspense, lazy } from "react";
import { createBrowserRouter, Navigate } from "react-router-dom";
import { AppLayout } from "../components/layout/AppLayout";
import { AdminLayout } from "../components/admin/AdminLayout";
import { ShopGate, AdminGate, OwnerGate } from "./guards";
import { Spinner } from "../components/ui/Feedback";
import { RequireAuth } from "./RequireAuth";

// Route-level code splitting keeps the initial bundle small; the POS and
// Builder are the heaviest screens and are rarely the landing page.
const LoginPage = lazy(() => import("../pages/LoginPage"));
const AccessPage = lazy(() => import("../pages/admin/AccessPage"));
const PaperLedgerPage = lazy(() => import("../pages/PaperLedgerPage"));
const WhatsAppPage = lazy(() => import("../pages/admin/WhatsAppPage"));
const AnalyticsPage = lazy(() => import("../pages/AnalyticsPage"));
const SetupWizard = lazy(() => import("../pages/SetupWizard"));
const OrdersPage = lazy(() => import("../pages/OrdersPage"));
const IncomePage = lazy(() => import("../pages/IncomePage"));
const CashPage = lazy(() => import("../pages/CashPage"));
const PhonesPage = lazy(() => import("../pages/admin/PhonesPage"));
const SignupPage = lazy(() => import("../pages/SignupPage"));
const DashboardPage = lazy(() => import("../pages/DashboardPage"));
const PosPage = lazy(() => import("../pages/pos/PosPage"));
const ReportsPage = lazy(() => import("../pages/ReportsPage"));
const EntityPage = lazy(() => import("../pages/entities/EntityPage"));
const SalesPage = lazy(() => import("../pages/SalesPage"));
const PurchasesPage = lazy(() => import("../pages/PurchasesPage"));
const ExpensesPage = lazy(() => import("../pages/ExpensesPage"));
const StockPage = lazy(() => import("../pages/StockPage"));
const BuilderPage = lazy(() => import("../pages/builder/BuilderPage"));
const ListDesignerPage = lazy(() => import("../pages/builder/ListDesignerPage"));
const RecordListPage = lazy(() => import("../pages/records/RecordListPage"));
const RecordDetailPage = lazy(() => import("../pages/records/RecordDetailPage"));
const UsersPage = lazy(() => import("../pages/admin/UsersPage"));
const BusinessPage = lazy(() => import("../pages/admin/BusinessPage"));
const SettingsPage = lazy(() => import("../pages/admin/SettingsPage"));
const BackupsPage = lazy(() => import("../pages/admin/BackupsPage"));
const AuditPage = lazy(() => import("../pages/admin/AuditPage"));
const RecyclePage = lazy(() => import("../pages/admin/RecyclePage"));
const ExtPage = lazy(() => import("../pages/admin/ExtPage"));
const AiAssistantPage = lazy(() => import("../pages/AiAssistantPage"));
const SuperAdminPage = lazy(() => import("../pages/admin/SuperAdminPage"));
const AdminAgentsPage = lazy(() => import("../pages/admin/AdminAgentsPage"));
const AdminAiLogPage = lazy(() => import("../pages/admin/AdminAiLogPage"));

const withSuspense = (element) => (
  <Suspense fallback={<Spinner />}>{element}</Suspense>
);

export const router = createBrowserRouter([
  { path: "/", element: <Navigate to="/dashboard" replace /> },
  { path: "/login", element: withSuspense(<LoginPage />) },
  { path: "/signup", element: withSuspense(<SignupPage />) },
  {
    // ---- Shop app (Owner + staff UI) ------------------------------------
    // Platform accounts are sent to their own console (ShopGate).
    element: <RequireAuth><ShopGate><AppLayout /></ShopGate></RequireAuth>,
    children: [
      { path: "dashboard", element: withSuspense(<DashboardPage />) },
      { path: "reports", element: withSuspense(<ReportsPage />) },
      { path: "pos", element: withSuspense(<PosPage />) },
      { path: "products", element: withSuspense(<EntityPage entityKey="products" />) },
      { path: "customers", element: withSuspense(<EntityPage entityKey="customers" />) },
      { path: "suppliers", element: withSuspense(<EntityPage entityKey="suppliers" />) },
      { path: "categories", element: withSuspense(<EntityPage entityKey="categories" />) },
      { path: "orders", element: withSuspense(<OrdersPage />) },
      { path: "income", element: withSuspense(<IncomePage />) },
      { path: "setup", element: <OwnerGate>{withSuspense(<SetupWizard />)}</OwnerGate> },
      { path: "paper-ledger", element: <OwnerGate>{withSuspense(<PaperLedgerPage />)}</OwnerGate> },
      { path: "whatsapp", element: <OwnerGate>{withSuspense(<WhatsAppPage />)}</OwnerGate> },
      { path: "analytics", element: <OwnerGate>{withSuspense(<AnalyticsPage />)}</OwnerGate> },
      { path: "cash", element: withSuspense(<CashPage />) },
      { path: "sales", element: withSuspense(<SalesPage />) },
      { path: "purchases", element: withSuspense(<PurchasesPage />) },
      { path: "expenses", element: withSuspense(<ExpensesPage />) },
      { path: "stock", element: withSuspense(<StockPage />) },
      // Owner-only pages: hidden from staff nav AND blocked at URL level.
      { path: "builder", element: <OwnerGate>{withSuspense(<BuilderPage />)}</OwnerGate> },
      { path: "builder/:tableId", element: <OwnerGate>{withSuspense(<ListDesignerPage />)}</OwnerGate> },
      { path: "lists/:tname", element: withSuspense(<RecordListPage />) },
      { path: "lists/:tname/:recordId", element: withSuspense(<RecordDetailPage />) },
      { path: "phones", element: <OwnerGate>{withSuspense(<PhonesPage />)}</OwnerGate> },
      { path: "users", element: <OwnerGate>{withSuspense(<UsersPage />)}</OwnerGate> },
      { path: "business", element: <OwnerGate>{withSuspense(<BusinessPage />)}</OwnerGate> },
      { path: "settings", element: <OwnerGate>{withSuspense(<SettingsPage />)}</OwnerGate> },
      { path: "backups", element: <OwnerGate>{withSuspense(<BackupsPage />)}</OwnerGate> },
      { path: "audit", element: <OwnerGate>{withSuspense(<AuditPage />)}</OwnerGate> },
      { path: "recycle", element: <OwnerGate>{withSuspense(<RecyclePage />)}</OwnerGate> },
      { path: "external", element: <OwnerGate>{withSuspense(<ExtPage />)}</OwnerGate> },
      { path: "ai", element: withSuspense(<AiAssistantPage />) },
      { path: "ai-access", element: withSuspense(<AccessPage />) },
    ],
  },
  {
    // ---- Platform Console (Admin-only UI, separate shell) ---------------
    path: "/admin",
    element: <RequireAuth><AdminGate><AdminLayout /></AdminGate></RequireAuth>,
    children: [
      { index: true, element: withSuspense(<SuperAdminPage />) },
      { path: "agents", element: withSuspense(<AdminAgentsPage />) },
      { path: "ai", element: withSuspense(<AdminAiLogPage />) },
    ],
  },
  { path: "*", element: <Navigate to="/" replace /> },
]);
