import { useRef, useState } from "react";
import { api } from "../api/client";
import { endpoints } from "../api/endpoints";
import { Button } from "../components/ui/Button";
import { RecoveryCode } from "../components/RecoveryCode";

/** First launch of the desktop app: create the shop and its Business Owner. The new owner is signed in already. */
export default function SignupPage() {
  const [form, setForm] = useState({ business_name: "", username: "", password: "" });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [code, setCode] = useState("");

  const picker = useRef(null);
  const importFile = async (file) => {
    if (!file) return;
    setError("");
    setSubmitting(true);
    try {
      await endpoints.firstImport(file);
      window.location.assign("/login");
    } catch (err) {
      setError(err.message);
      setSubmitting(false);
    }
  };

  const set = (key) => (event) => setForm((f) => ({ ...f, [key]: event.target.value }));

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const made = await api.post("/api/auth/signup", { ...form, display_name: form.username.trim() });
      setCode(made.recovery_code);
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
          <RecoveryCode code={code} onDone={() => window.location.assign("/dashboard")} />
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
              onChange={set("business_name")} placeholder="e.g. Al-Madina Store" />
          </div>
          <div className="field-group">
            <label htmlFor="su-username">Username</label>
            <input id="su-username" maxLength={64} required value={form.username}
              autoComplete="username" onChange={set("username")} placeholder="no spaces, e.g. ahmed" />
          </div>
          <div className="field-group">
            <label htmlFor="su-password">Password (min 8 characters)</label>
            <input id="su-password" type="password" maxLength={128} required minLength={8}
              autoComplete="new-password" value={form.password} onChange={set("password")} />
          </div>
          <Button type="submit" size="lg" loading={submitting} className="login-card__submit">
            Create my shop
          </Button>
        </form>
        <p className="login-card__hint">
          <input ref={picker} type="file" accept=".zip" hidden onChange={(e) => importFile(e.target.files[0])} />
          <button type="button" className="btn btn--ghost" disabled={submitting} onClick={() => picker.current?.click()}>
            I have a shop file
          </button>
        </p>
      </div>
    </div>
  );
}
