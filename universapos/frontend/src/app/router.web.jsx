// The website: learn, download, get help, and sign in to the platform consoles. Shops are created in the desktop app. No POS routes;
// those live in router.desktop.jsx. Public forms stay, because shop customers
// open them without the app.
import { Suspense, lazy } from "react";
import { createBrowserRouter, Navigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { AdminLayout } from "../components/admin/AdminLayout";
import { Spinner } from "../components/ui/Feedback";

const HomePage = lazy(() => import("../pages/HomePage"));
const AgentSignupPage = lazy(() => import("../pages/AgentSignupPage"));
const AgentInstallPage = lazy(() => import("../pages/AgentInstallPage"));
const PublicFormPage = lazy(() => import("../pages/PublicFormPage"));
const DownloadPage = lazy(() => import("../pages/site/DownloadPage"));
const DocsPage = lazy(() => import("../pages/site/DocsPage"));
const SupportPage = lazy(() => import("../pages/site/SupportPage"));

const OwnerPage = lazy(() => import("../pages/site/OwnerPage"));
const SignInPage = lazy(() => import("../pages/site/SignInPage"));
const SuperAdminPage = lazy(() => import("../pages/admin/SuperAdminPage"));
const AdminAgentsPage = lazy(() => import("../pages/admin/AdminAgentsPage"));
const AdminAiLogPage = lazy(() => import("../pages/admin/AdminAiLogPage"));

/** Only the website server's administrator; the server refuses everyone else anyway. */
function Console() {
  const { status, user } = useAuth();
  if (status === "loading") return <Spinner />;
  if (user?.role !== "superadmin") return <Navigate to="/signin" replace />;
  return <AdminLayout />;
}

const page = (path, Page) => ({
  path,
  element: <Suspense fallback={<Spinner />}><Page /></Suspense>,
});

export const router = createBrowserRouter([
  page("/", HomePage),
  page("/agent/signup", AgentSignupPage),
  page("/agent/install", AgentInstallPage),
  page("/public/:tname", PublicFormPage),
  page("/download", DownloadPage),
  // not /docs: the API server already serves its own page there
  page("/guides", DocsPage),
  page("/support", SupportPage),
  page("/signin", SignInPage),
  page("/owner", OwnerPage),
  { path: "/login", element: <Navigate to="/signin" replace /> },
  {
    path: "/admin",
    element: <Console />,
    children: [page("", SuperAdminPage), page("agents", AdminAgentsPage), page("ai", AdminAiLogPage)].map(
      (r) => (r.path ? r : { index: true, element: r.element })),
  },
  { path: "*", element: <Navigate to="/" replace /> },
]);
