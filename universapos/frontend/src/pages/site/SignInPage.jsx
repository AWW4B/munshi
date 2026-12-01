import { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { Link } from "react-router-dom";
import { SiteShell } from "./SiteShell";

/** The website's way in. Shop owners come first; the platform and the server's administrator are small links. */
export default function SignInPage() {
  const { status, user, signIn, signOut } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ username: "", password: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (key) => (event) => setForm((f) => ({ ...f, [key]: event.target.value }));

  if (status === "authenticated" && user?.role === "superadmin") return <Navigate to="/admin" replace />;

  const submit = async (event) => {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      const me = await signIn(form.username.trim(), form.password, null);
      if (me.role === "superadmin") navigate("/admin");
      else {
        await signOut();
        setError("That is a shop account. Shops are run in the desktop app on the shop computer, or on a paired phone.");
      }
    } catch (err) {
      setError(err.message);
    }
    setBusy(false);
  };

  return (
    <SiteShell title="Sign in">
      <div className="signin">
        <section className="signin__main" aria-label="Shop owners and staff">
          <h2>Shop owners and staff</h2>
          <p>Your shop runs on your own computer, and your records stay there. Use the desktop app, or pair a phone under Settings, then Phones.
            Owners can also see live figures here: turn on the web dashboard under Settings, then Business.</p>
          <Link className="s-btn s-btn--big" to="/owner">Open the owner dashboard</Link>
          <Link className="s-link" to="/download">Get the app</Link>
        </section>

        <section className="signin__small" aria-label="Platform and server">
          <p>For the Project Owner, developers and testers: <a href="/cloud/platform">the platform dashboard</a>.</p>
          <details>
            <summary>Website server administrator</summary>
            <p>Its shop accounts, standalone AI agents and AI use.</p>
            {error && <p className="alert" role="alert">{error}</p>}
            <form onSubmit={submit}>
              <div className="field"><label htmlFor="signin-user">Administrator username</label>
                <input id="signin-user" maxLength={64} autoComplete="username" required value={form.username} onChange={set("username")} /></div>
              <div className="field"><label htmlFor="signin-pass">Password</label>
                <input id="signin-pass" maxLength={128} type="password" autoComplete="current-password" required value={form.password} onChange={set("password")} /></div>
              <button type="submit" className="s-btn" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
            </form>
          </details>
        </section>
      </div>
    </SiteShell>
  );
}
