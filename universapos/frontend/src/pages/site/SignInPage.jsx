import { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { Button } from "../../components/ui/Button";
import { SiteShell } from "./SiteShell";

/** The website's way in. Platform accounts live on the online service; older accounts live on the website server. */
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
      <div className="signin-grid">
        <section className="card" aria-label="Platform dashboard">
          <h2>Platform dashboard</h2>
          <p>For the Project Owner, Developers and Testers: assistant approvals, shop computers, health, requests, errors, cost and platform accounts.</p>
          <a className="lp-btn lp-btn--navy" href="/cloud/platform">Open the platform dashboard</a>
        </section>
        <section className="card" aria-label="Website server console">
          <h2>Website server console</h2>
          <p className="muted">For the website server&apos;s administrator: its shop accounts, standalone AI agents and AI use.</p>
          {error && <div className="error-banner" role="alert"><span>{error}</span></div>}
          <form onSubmit={submit}>
            <div className="field-group"><label htmlFor="signin-user">Administrator username</label>
              <input id="signin-user" maxLength={64} autoComplete="username" required value={form.username} onChange={set("username")} /></div>
            <div className="field-group"><label htmlFor="signin-pass">Password</label>
              <input id="signin-pass" maxLength={128} type="password" autoComplete="current-password" required value={form.password} onChange={set("password")} /></div>
            <Button type="submit" loading={busy}>Sign in</Button>
          </form>
        </section>
        <section className="card" aria-label="Shop owners">
          <h2>Shop owners and staff</h2>
          <p>Your shop runs on your own computer, and your records stay there. Use the desktop app, or pair a phone under Manage, Phones. Owners can also see live figures here: turn on the web dashboard under Manage, Business.</p>
          <a className="lp-btn lp-btn--navy" href="/owner">Open the owner dashboard</a>
          <a className="lp-btn lp-btn--ghost" href="/download">Get the app</a>
        </section>
      </div>
    </SiteShell>
  );
}
