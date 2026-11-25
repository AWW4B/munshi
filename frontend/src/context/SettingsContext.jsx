import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import { useAuth } from "./AuthContext";
import { formatMoney } from "../lib/format";

const SettingsContext = createContext(null);

/** Shop-level settings (currency, shop name, …) loaded once per session. */
export function SettingsProvider({ children }) {
  const { status } = useAuth();
  const [settings, setSettings] = useState({});

  useEffect(() => {
    if (status !== "authenticated") {
      setSettings({});
      return;
    }
    const controller = new AbortController();
    api.get("/api/settings", { signal: controller.signal }).then(
      (data) => setSettings(data ?? {}),
      () => { /* non-fatal: pages degrade to defaults */ },
    );
    return () => controller.abort();
  }, [status]);

  const value = useMemo(
    () => ({
      settings,
      setSettings,
      money: (value) => formatMoney(value, settings),
    }),
    [settings],
  );

  return <SettingsContext.Provider value={value}>{children}</SettingsContext.Provider>;
}

export function useSettings() {
  const ctx = useContext(SettingsContext);
  if (!ctx) throw new Error("useSettings must be used inside <SettingsProvider>");
  return ctx;
}
