import { useCallback, useEffect, useState } from "react";
import { SiteShell } from "./SiteShell";

// The links this device keeps: [{ shop, key, name }]. The keys stay in this browser.
const SAVED = "upos_owner_shops";
const LINK = /([A-Za-z0-9_-]{4,80})\.([A-Za-z0-9_-]{43})$/;
const encode = (text) => new TextEncoder().encode(text);

function saved() {
  try {
    return JSON.parse(localStorage.getItem(SAVED)) ?? [];
  } catch {
    return [];
  }
}

function keep(shops) {
  try {
    localStorage.setItem(SAVED, JSON.stringify(shops));
  } catch {
    // private window: the link works until the page is closed
  }
}

function added(shops, text) {
  const found = LINK.exec(text.trim());
  if (!found) return null;
  const [, shop, key] = found;
  return [...shops.filter((s) => s.shop !== shop), { shop, key }];
}

async function figures({ shop, key }) {
  const raw = Uint8Array.from(atob(key.replace(/-/g, "+").replace(/_/g, "/") + "="), (c) => c.charCodeAt(0));
  const secret = await crypto.subtle.importKey("raw", raw, "AES-GCM", false, ["encrypt", "decrypt"]);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const id = crypto.randomUUID();
  const sealed = await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: encode("upos-owner-v1:ask") },
    secret, encode(JSON.stringify({ at: Date.now() / 1000, id })));
  const response = await fetch(`/cloud/v1/owner/${shop}`, { method: "POST", body: new Blob([iv, sealed]) });
  if (!response.ok) {
    const detail = (await response.json().catch(() => null))?.detail;
    throw new Error(detail || "The shop computer did not answer.");
  }
  const reply = new Uint8Array(await response.arrayBuffer());
  const plain = await crypto.subtle.decrypt(
    { name: "AES-GCM", iv: reply.slice(0, 12), additionalData: encode("upos-owner-v1:answer") }, secret, reply.slice(12));
  const data = JSON.parse(new TextDecoder().decode(plain));
  if (data.id !== id) throw new Error("The answer did not match the request.");
  if (data.error) throw new Error(data.error);
  return data;
}

function Shop({ entry, round, onForget }) {
  const [state, setState] = useState({});
  useEffect(() => {
    let gone = false;
    figures(entry).then(
      (data) => !gone && setState({ data, at: new Date() }),
      (err) => !gone && setState((s) => ({ ...s, error: err.message })));
    return () => { gone = true; };
  }, [entry, round]);

  const { data, error, at } = state;
  const money = (n) => `${data.currency} ${Number(n ?? 0).toLocaleString()}`;
  const tiles = data && [
    ["Sales today", money(data.sales_today)], ["Sales today (count)", data.count_today],
    ["This month", money(data.sales_month)], ["Profit today", money(data.profit_today)],
    ["Cash in open drawers", money(data.expected_cash)], ["Customers owe", money(data.receivables)],
    ["You owe suppliers", money(data.payables)], ["Held sales", data.held_sales],
  ];
  return (
    <section className="owner-shop">
      <h2>{data?.shop ?? "Shop"}</h2>
      {error && <p role="alert">{error}</p>}
      {!data && !error && <p role="status">Asking the shop computer…</p>}
      {data && (
        <>
          <p>As of {at.toLocaleTimeString()}{error ? " (older figures)" : ""}</p>
          <dl style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: "12px" }}>
            {tiles.map(([name, value]) => (
              <div key={name}><dt>{name}</dt><dd style={{ margin: 0, fontSize: "1.35rem", fontWeight: 600 }}>{value}</dd></div>
            ))}
          </dl>
          <h3>Low stock</h3>
          {data.low_stock.length === 0 ? <p>Nothing is low.</p>
            : <ul>{data.low_stock.map((p) => <li key={p.name}>{p.name}: {p.qty}</li>)}</ul>}
          <p>Phones paired: {data.phones}. Last backup: {data.last_backup ?? "none yet"}.</p>
        </>
      )}
      <button type="button" className="lp-btn" onClick={onForget}>Forget this shop on this device</button>
    </section>
  );
}

/** The Owner's read-only figures, fetched encrypted from each shop computer. */
export default function OwnerPage() {
  const [shops, setShops] = useState(() => added(saved(), window.location.hash) ?? saved());
  const [round, setRound] = useState(0);
  const [pasted, setPasted] = useState("");
  const [wrong, setWrong] = useState(false);
  const change = useCallback((next) => { keep(next); setShops(next); }, []);

  useEffect(() => {
    // the key must not stay in the address bar or the history
    if (window.location.hash) window.history.replaceState(null, "", window.location.pathname);
    keep(shops);
  }, [shops]);
  useEffect(() => {
    const timer = setInterval(() => { if (!document.hidden) setRound((n) => n + 1); }, 60_000);
    return () => clearInterval(timer);
  }, []);

  const add = (event) => {
    event.preventDefault();
    const next = added(shops, pasted);
    setWrong(!next);
    if (next) {
      change(next);
      setPasted("");
    }
  };

  return (
    <SiteShell title="Owner dashboard">
        <p>
          Live figures from your shop computer, read only. They travel encrypted with a key that only your link holds,
          so the online service cannot read them. The shop computer must be on, with the app open and internet.
        </p>
        {shops.length > 0 && <button type="button" className="lp-btn" onClick={() => setRound((n) => n + 1)}>Refresh</button>}
        {shops.map((entry) => (
          <Shop key={entry.shop + entry.key} entry={entry} round={round}
            onForget={() => change(shops.filter((s) => s.shop !== entry.shop))} />
        ))}
        <h2>{shops.length ? "Add another shop" : "Add your shop"}</h2>
        <p>In the desktop app open Manage, Business, turn on the web dashboard, and open its link here (or paste it).</p>
        <form onSubmit={add}>
          <label htmlFor="owner-link">Dashboard link</label>{" "}
          <input id="owner-link" maxLength={200} value={pasted} onChange={(e) => setPasted(e.target.value)}
            autoComplete="off" style={{ minWidth: 260 }} />{" "}
          <button type="submit" className="lp-btn lp-btn--navy">Add</button>
          {wrong && <p role="alert">That is not a dashboard link.</p>}
        </form>
        <p>Anyone who has the link can see these figures. If a device is lost, make a new link on the shop computer.</p>
    </SiteShell>
  );
}
