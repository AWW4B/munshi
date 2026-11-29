import { Navigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

/** Gate for the shop app: shop roles only. Platform accounts never see shop screens. */
export function ShopGate({ children }) {
  const { user } = useAuth();
  if (user?.role === "superadmin") {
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
  const owner = user?.role === "owner";
  if (!owner) return <Navigate to="/dashboard" replace />;
  return children;
}
