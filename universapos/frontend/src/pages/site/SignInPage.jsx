import { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { SitePage } from "../../components/site/SiteParts";

// The same keys the owner dashboard reads (see OwnerPage): [{ shop, key }], kept in this browser only.
const SAVED = "upos_owner_shops";
const KEY = /^[A-Za-z0-9_-]{43}$/;
const LINK = /([A-Za-z0-9_-]{4,80})\.([A-Za-z0-9_-]{43})$/;

const ROLES = [
  { id: "owner", name: "Shop owner", first: "Shop ID", second: "Access key" },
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
        // a pasted private link holds both parts
        const pasted = LINK.exec(form.id.trim()) ?? LINK.exec(form.secret.trim());
        const shop = pasted ? pasted[1] : form.id.trim();
        const key = pasted ? pasted[2] : form.secret.trim();
        if (!shop || !KEY.test(key)) throw new Error("Check the shop ID and the access key. Paste your private link into either box.");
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
              <input id="in-id" autoFocus required maxLength={200} autoComplete={role.id === "owner" ? "off" : "username"} value={form.id} onChange={set("id")} /></div>
            <div className="field"><label htmlFor="in-secret">{role.second}</label>
              <input id="in-secret" required maxLength={200} type="password" autoComplete={role.id === "owner" ? "off" : "current-password"} value={form.secret} onChange={set("secret")} /></div>
            <button type="submit" className="s-btn s-btn--big" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
            <button type="button" className="login__back" onClick={() => { setRole(null); setError(""); setForm({ id: "", secret: "" }); }}>Not {role.name.toLowerCase()}?</button>
          </form>
        )}
      </div>
    </SitePage>
  );
}
