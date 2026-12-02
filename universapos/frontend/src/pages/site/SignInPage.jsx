import { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { SitePage } from "../../components/site/SiteParts";

// The same keys the owner dashboard reads (see OwnerPage): [{ shop, key }], kept in this browser only.
const SAVED = "upos_owner_shops";

/** The same key the shop computer makes from the same username and password (see web_dashboard.derive_key). */
async function ownerKey(username, password) {
  const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(password), "PBKDF2", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", iterations: 200000,
    salt: new TextEncoder().encode("upos-owner-web:" + username.trim().toLowerCase()) }, base, 256);
  return btoa(String.fromCharCode(...new Uint8Array(bits))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

const ROLES = [
  { id: "owner", name: "Shop owner", first: "Username", second: "Password" },
  { id: "platform", name: "Platform team", first: "Username", second: "Password" },
  { id: "admin", name: "Server admin", first: "Username", second: "Password" },
];

/** One way in: choose who you are, then give your ID and password. */
export default function SignInPage() {
  const { status, user, signIn, signOut } = useAuth();
  const navigate = useNavigate();
  const [role, setRole] = useState(null);
  const [form, setForm] = useState({ id: "", secret: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (key) => (event) => setForm((f) => ({ ...f, [key]: event.target.value }));

  if (status === "authenticated" && user?.role === "superadmin") return <Navigate to="/admin" replace />;

  const submit = async (event) => {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      if (role.id === "owner") {
        // the username and password you made in the app; the shop is found online, the key is worked out here
        const response = await fetch("/cloud/v1/accounts/login", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ username: form.id.trim(), password: form.secret }),
        });
        if (!response.ok) throw new Error((await response.json().catch(() => null))?.detail || "Wrong username or password.");
        const { shop_id: shop } = await response.json();
        if (!shop) throw new Error("Turn on the web dashboard in the app first: Settings, then Business.");
        const key = await ownerKey(form.id, form.secret);
        let kept = [];
        try { kept = JSON.parse(localStorage.getItem(SAVED)) ?? []; } catch { /* nothing kept yet */ }
        try { localStorage.setItem(SAVED, JSON.stringify([...kept.filter((s) => s.shop !== shop), { shop, key }])); } catch { /* private window */ }
        navigate("/owner");
      } else if (role.id === "platform") {
        const response = await fetch("/cloud/v1/platform/login", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ username: form.id.trim(), password: form.secret }),
        });
        if (!response.ok) throw new Error((await response.json().catch(() => null))?.detail || "Wrong username or password.");
        window.location.assign("/cloud/platform");
        return;
      } else {
        const me = await signIn(form.id.trim(), form.secret, null);
        if (me.role === "superadmin") navigate("/admin");
        else {
          await signOut();
          throw new Error("This account is not a server administrator.");
        }
      }
    } catch (err) {
      setError(err.message);
    }
    setBusy(false);
  };

  return (
    <SitePage>
      <div className="login">
        <h1>Sign in</h1>
        {!role ? (
          <div className="login__roles" role="group" aria-label="Sign in as">
            {ROLES.map((r) => (
              <button key={r.id} type="button" className="login__role" onClick={() => { setRole(r); setError(""); }}>{r.name}</button>
            ))}
          </div>
        ) : (
          <form onSubmit={submit}>
            <p className="login__who">{role.name}</p>
            {error && <p className="alert" role="alert">{error}</p>}
            <div className="field"><label htmlFor="in-id">{role.first}</label>
              <input id="in-id" autoFocus required maxLength={200} autoComplete="username" value={form.id} onChange={set("id")} /></div>
            <div className="field"><label htmlFor="in-secret">{role.second}</label>
              <input id="in-secret" required maxLength={200} type="password" autoComplete="current-password" value={form.secret} onChange={set("secret")} /></div>
            <button type="submit" className="s-btn s-btn--big" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
            <button type="button" className="login__back" onClick={() => { setRole(null); setError(""); setForm({ id: "", secret: "" }); }}>Not {role.name.toLowerCase()}?</button>
          </form>
        )}
      </div>
    </SitePage>
  );
}
