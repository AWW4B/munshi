// The website: learn, create an account, download, get help. No POS routes;
// those live in router.desktop.jsx. Public forms stay, because shop customers
// open them without the app.
import { Suspense, lazy } from "react";
import { createBrowserRouter, Navigate } from "react-router-dom";
import { Spinner } from "../components/ui/Feedback";

const HomePage = lazy(() => import("../pages/HomePage"));
const SignupPage = lazy(() => import("../pages/SignupPage"));
const AgentSignupPage = lazy(() => import("../pages/AgentSignupPage"));
const AgentInstallPage = lazy(() => import("../pages/AgentInstallPage"));
const PublicFormPage = lazy(() => import("../pages/PublicFormPage"));
const DownloadPage = lazy(() => import("../pages/site/DownloadPage"));
const DocsPage = lazy(() => import("../pages/site/DocsPage"));
const SupportPage = lazy(() => import("../pages/site/SupportPage"));

const page = (path, Page) => ({
  path,
  element: <Suspense fallback={<Spinner />}><Page /></Suspense>,
});

export const router = createBrowserRouter([
  page("/", HomePage),
  page("/signup", SignupPage),
  page("/agent/signup", AgentSignupPage),
  page("/agent/install", AgentInstallPage),
  page("/public/:tname", PublicFormPage),
  page("/download", DownloadPage),
  // not /docs: the API server already serves its own page there
  page("/guides", DocsPage),
  page("/support", SupportPage),
  { path: "*", element: <Navigate to="/" replace /> },
]);
