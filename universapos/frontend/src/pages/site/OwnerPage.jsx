import { useCallback, useEffect, useState } from "react";
import { SiteFooter, SiteHeader } from "../../components/site/SiteParts";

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

function Shop({ entry, round, onForget, onRefresh }) {
  const [state, setState] = useState({});
  useEffect(() => {
    let gone = false;
    figures(entry).then(
      (data) => !gone && setState({ data, at: new Date() }),
      (err) => !gone && setState((s) => ({ ...s, error: err.message })));
    return () => { gone = true; };
  }, [entry, round]);

  const { data, error, at } = state;
  const money = (n) => `${Number(n) < 0 ? "\u2212 " : ""}${data.currency} ${Math.abs(Number(n ?? 0)).toLocaleString("en-US")}`;
  const time = (d) => d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" }).toLowerCase();
  const loss = data && Number(data.profit_today) < 0;
  return (
    <section aria-label={data?.shop ?? "Shop"}>
      <div className="owner__head">
        <h1>{data?.shop ?? "Your shop"}</h1>
        <button type="button" className="link-btn" onClick={onRefresh}>{at ? `Updated ${time(at)}` : "Refresh"}</button>
      </div>
      {error && <p className="alert" role="alert">{error}{data ? " Showing the figures from before." : ""}</p>}
      {!data && !error && <p role="status" className="quiet">Asking the shop computer…</p>}
      {data && (
        <>
          <div className="headline"><span className="quiet">Sales today</span><b>{money(data.sales_today)}</b>
            <span className="quiet">{data.count_today} {Number(data.count_today) === 1 ? "bill" : "bills"} · This month {money(data.sales_month)}</span></div>
          <p className={loss ? "bad" : ""} style={{ marginTop: 16, fontWeight: 600 }}>
            {loss ? "Loss today" : "Profit today"}: {money(Math.abs(Number(data.profit_today)))}
          </p>
          <h2>Money</h2>
          <ul className="rows">
            <li><span>Cash in drawers</span><span>{money(data.expected_cash)}</span></li>
            <li><span>Customers owe you</span><span>{money(data.receivables)}</span></li>
            <li><span>You owe suppliers</span><span>{money(data.payables)}</span></li>
          </ul>
          <h2>Needs attention</h2>
          {data.low_stock.length === 0 && Number(data.held_sales) === 0 ? <p className="quiet">Nothing needs you right now.</p> : (
            <ul className="rows">
              {data.low_stock.map((p) => <li key={p.name}><span>{p.name}</span><span className={Number(p.qty) <= 0 ? "bad" : ""}>{Number(p.qty) <= 0 ? "Out" : `${p.qty} left`}</span></li>)}
              {Number(data.held_sales) > 0 && <li><span>Held sales on the computer</span><span>{data.held_sales}</span></li>}
            </ul>
          )}
          <p className="quiet" style={{ marginTop: 16 }}>Phones paired: {data.phones}. Last backup: {data.last_backup ?? "none yet"}.</p>
        </>
      )}
      <button type="button" className="link-btn" onClick={onForget}>Forget this shop on this device</button>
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
    <div className="site">
      <SiteHeader />
      <main className="owner">
        {shops.map((entry) => (
          <Shop key={entry.shop + entry.key} entry={entry} round={round} onRefresh={() => setRound((n) => n + 1)}
            onForget={() => change(shops.filter((s) => s.shop !== entry.shop))} />
        ))}
        {shops.length === 0 && <h1>Owner dashboard</h1>}
        <details open={shops.length === 0} style={{ marginTop: 24 }}>
          <summary style={{ fontWeight: 600, cursor: "pointer" }}>{shops.length ? "Add another shop" : "Add your shop"}</summary>
          <p className="quiet">Live figures from your shop computer, read only. They travel encrypted with a key that only your link holds.
            In the desktop app open Settings, then Business, turn on the web dashboard, and open its link here (or paste it).</p>
          <form onSubmit={add} className="signin__small" style={{ border: 0, paddingTop: 8 }}>
            <div className="field"><label htmlFor="owner-link">Dashboard link</label>
              <input id="owner-link" maxLength={200} value={pasted} onChange={(e) => setPasted(e.target.value)} autoComplete="off" /></div>
            <button type="submit" className="s-btn">Add</button>
            {wrong && <p className="alert" role="alert">That is not a dashboard link.</p>}
          </form>
          <p className="quiet">Anyone who has the link can see these figures. If a device is lost, make a new link on the shop computer.</p>
        </details>
      </main>
      <SiteFooter />
    </div>
  );
}
