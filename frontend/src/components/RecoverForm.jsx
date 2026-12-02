import { Brand } from "./Brand";
import { useState } from "react";
import { api } from "../api/client";
import { Button } from "./ui/Button";
import { RecoveryCode } from "./RecoveryCode";

/** Sign-in screen: a forgotten Business Owner password, set again with the recovery code. */
export function RecoverForm({ onClose }) {
  const [form, setForm] = useState({ username: "", recovery_code: "", new_password: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [fresh, setFresh] = useState("");
  const set = (key) => (event) => setForm((f) => ({ ...f, [key]: event.target.value }));

  const submit = async (event) => {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      setFresh((await api.post("/api/auth/recover", form)).recovery_code);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login-screen">
      <div className="login-card">
        <div className="login-card__brand"><Brand height={36} /></div>
        {fresh ? (
          <>
            <p><b>Your password is changed.</b> The old code no longer works.</p>
            <RecoveryCode code={fresh} onDone={onClose} />
          </>
        ) : (
          <>
            <p className="muted">
              For the Business Owner. Other staff ask an owner to set a new password under Manage, Staff.
            </p>
            {error && <div className="error-banner" role="alert"><span>{error}</span></div>}
            <form onSubmit={submit}>
              <div className="field-group">
                <label htmlFor="rec-user">Username</label>
                <input id="rec-user" maxLength={64} required autoFocus value={form.username} onChange={set("username")} />
              </div>
              <div className="field-group">
                <label htmlFor="rec-code">Recovery code</label>
                <input id="rec-code" maxLength={64} required autoComplete="off" value={form.recovery_code}
                  onChange={set("recovery_code")} />
              </div>
              <div className="field-group">
                <label htmlFor="rec-new">New password (min 8 characters)</label>
                <input id="rec-new" type="password" maxLength={128} minLength={8} required autoComplete="new-password"
                  value={form.new_password} onChange={set("new_password")} />
              </div>
              <Button type="submit" size="lg" loading={busy} className="login-card__submit">Set new password</Button>
            </form>
            <p className="login-card__hint">
              <button type="button" className="btn btn--ghost btn--sm" onClick={onClose}>Back to sign in</button>
            </p>
          </>
        )}
      </div>
    </div>
  );
}
