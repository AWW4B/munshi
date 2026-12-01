import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { SITE } from "../lib/site";
import { Button } from "../components/ui/Button";
import { RecoveryCode } from "../components/RecoveryCode";

/**
 * Shop creation: the business and its Owner account. In the desktop app the new
 * owner goes straight in; on the website they are pointed to the download.
 */
export default function SignupPage() {
  const [form, setForm] = useState({
    business_name: "", username: "", display_name: "", password: "",
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [created, setCreated] = useState("");
  const [code, setCode] = useState("");

  const set = (key) => (event) =>
    setForm((f) => ({ ...f, [key]: event.target.value }));

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const made = await api.post("/api/auth/signup", form);
      setCode(made.recovery_code);
      // Desktop app: stay signed in, and go on once the recovery code is saved.
      if (SITE) return;
      setCreated(form.username.trim());
      // The API signs the owner in; the website has nothing to be signed in to.
      await api.post("/api/auth/logout").catch(() => {});
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  if (code) {
    return (
      <div className="login-screen">
        <div className="login-card">
          <div className="login-card__brand">Universal <em>POS</em> System</div>
          {/* a full load makes the app read the new session */}
          <RecoveryCode code={code} onDone={() => (SITE ? window.location.assign("/dashboard") : setCode(""))} />
        </div>
      </div>
    );
  }

  if (created) {
    return (
      <div className="login-screen">
        <div className="login-card" role="status">
          <div className="login-card__brand">Universal <em>POS</em> System</div>
          <p><b>Your shop is ready.</b></p>
          <p className="muted">
            Download the desktop app and sign in as <b>{created}</b> with the
            password you just chose.
          </p>
          <Link to="/download" className="btn btn--primary btn--lg login-card__submit">
            Download the app
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="login-screen">
      <div className="login-card">
        <div className="login-card__brand">Universal <em>POS</em> System</div>
        <p className="muted">Create your shop. It takes less than a minute.</p>
        {error && (
          <div className="error-banner" role="alert">
            <span>{error}</span>
          </div>
        )}
        <form onSubmit={handleSubmit}>
          <div className="field-group">
            <label htmlFor="su-shop">Shop name</label>
            <input id="su-shop" maxLength={120} autoFocus required value={form.business_name}
              onChange={set("business_name")}
              placeholder="e.g. Al-Madina Store" />
          </div>
          <div className="field-group">
            <label htmlFor="su-username">Owner username</label>
            <input id="su-username" maxLength={64} required value={form.username}
              autoComplete="username" onChange={set("username")}
              placeholder="no spaces, e.g. ahmed" />
          </div>
          <div className="field-group">
            <label htmlFor="su-display">Your name (optional)</label>
            <input id="su-display" value={form.display_name}
              onChange={set("display_name")} placeholder="Ahmed Khan" />
          </div>
          <div className="field-group">
            <label htmlFor="su-password">Password (min 8 characters)</label>
            <input id="su-password" type="password" maxLength={128} required minLength={8}
              autoComplete="new-password" value={form.password}
              onChange={set("password")} />
          </div>
          <Button type="submit" size="lg" loading={submitting}
            className="login-card__submit">
            Create my shop
          </Button>
        </form>
        <p className="muted login-card__hint">
          Already have a shop? {SITE ? <Link to="/login">Sign in</Link> : <Link to="/download">Download the app</Link>}
        </p>
      </div>
    </div>
  );
}