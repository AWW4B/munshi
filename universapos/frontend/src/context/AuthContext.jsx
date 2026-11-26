import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, setActingBusiness, setUnauthorizedHandler } from "../api/client";

const AuthContext = createContext(null);

function clearActingBusiness() {
  setActingBusiness(null);
  localStorage.removeItem("actingBusiness");
}

/**
 * Owns the session lifecycle: bootstrapping, sign-in/out and 401 handling.
 * `status` is one of "loading" | "authenticated" | "anonymous".
 *
 * The session lives in an HttpOnly cookie managed by the server — this code
 * never sees or stores the token.
 */
export function AuthProvider({ children }) {
  const [status, setStatus] = useState("loading");
  const [user, setUser] = useState(null);

  const clearLocalSession = useCallback(() => {
    clearActingBusiness();
    setUser(null);
    setStatus("anonymous");
  }, []);

  const signOut = useCallback(async () => {
    try {
      await api.post("/api/auth/logout");
    } finally {
      // Local state must still be cleared if the server is unreachable or the
      // cookie has already expired. Unauthorized responses use the handler
      // below directly, avoiding a recursive logout request.
      clearLocalSession();
    }
  }, [clearLocalSession]);

  useEffect(() => {
    setUnauthorizedHandler(clearLocalSession);
    return () => setUnauthorizedHandler(null);
  }, [clearLocalSession]);

  useEffect(() => {
    let cancelled = false;
    async function bootstrap() {
      try {
        // the cookie tells the server who we are; if it's absent/expired
        // this returns 401 and we land on the anonymous state
        const me = await api.get("/api/auth/me");
        if (!cancelled) {
          if (me.role !== "superadmin") clearActingBusiness();
          setUser(me);
          setStatus("authenticated");
        }
      } catch {
        if (!cancelled) setStatus("anonymous");
      }
    }
    bootstrap();
    return () => { cancelled = true; };
  }, []);

  const signIn = useCallback(async (username, password, businessId) => {
    const { user: me } = await api.post("/api/auth/login", {
      username, password, business_id: businessId ?? null,
    });
    if (me.role !== "superadmin") clearActingBusiness();
    setUser(me);
    setStatus("authenticated");
    return me;
  }, []);

  const signUp = useCallback(async (payload) => {
    const { user: me } = await api.post("/api/auth/signup", payload);
    clearActingBusiness();
    setUser(me);
    setStatus("authenticated");
    return me;
  }, []);

  const value = useMemo(
    () => ({ status, user, signIn, signUp, signOut,
             isOwner: user?.role === "owner" || user?.role === "superadmin",
             isSuper: user?.role === "superadmin" }),
    [status, user, signIn, signUp, signOut],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
