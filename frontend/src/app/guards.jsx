import { Navigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

/** The super admin's acting tenant, if any (survives full-page reloads). */
export function actingBusiness() {
  return Number(localStorage.getItem("actingBusiness")) || null;
}

/**
 * Gate for the shop app (POS). Every business role passes; the platform
 * super admin passes only while explicitly acting as a shop — otherwise
 * they are bounced to their own Platform Console at /admin.
 */
export function ShopGate({ children }) {
  const { user } = useAuth();
  if (user?.role === "superadmin" && !actingBusiness()) {
    return <Navigate to="/admin" replace />;
  }
  return children;
}

/** Gate for the Platform Console: super admin only, everyone else → shop app. */
export function AdminGate({ children }) {
  const { user } = useAuth();
  if (user?.role !== "superadmin") {
    return <Navigate to="/dashboard" replace />;
  }
  return children;
}

/** Gate for owner-only pages inside the shop app (Builder, Users, Backups…).
 *  Managers/cashiers never reach them, even by typing the URL. */
export function OwnerGate({ children }) {
  const { user } = useAuth();
  const owner = user?.role === "owner" || user?.role === "superadmin";
  if (!owner) return <Navigate to="/dashboard" replace />;
  return children;
}
