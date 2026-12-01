import { useState } from "react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import { Button } from "./ui/Button";
import { Modal } from "./ui/Modal";
import { RecoveryCode } from "./RecoveryCode";

/** Your own password, and for the Business Owner a new recovery code. */
export function AccountDialog({ onClose }) {
  const { user } = useAuth();
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(path, body, done) {
    setBusy(true);
    try {
      done(await api.post(path, body));
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  }

  const change = (event) => {
    event.preventDefault();
    run("/api/auth/password", { current_password: current, new_password: next }, () => {
      toast.success("Password changed");
      onClose();
    });
  };

  return (
    <Modal title="My password" onClose={onClose}>
      {code ? (
        <RecoveryCode code={code} onDone={onClose} />
      ) : (
        <form onSubmit={change}>
          <div className="field-group">
            <label htmlFor="own-current">Current password</label>
            <input id="own-current" type="password" maxLength={128} required autoComplete="current-password"
              value={current} onChange={(event) => setCurrent(event.target.value)} />
          </div>
          <div className="field-group">
            <label htmlFor="own-new">New password (min 8 characters)</label>
            <input id="own-new" type="password" maxLength={128} minLength={8} autoComplete="new-password"
              value={next} onChange={(event) => setNext(event.target.value)} />
          </div>
          <div className="modal-actions">
            {user?.rank === "business_owner" && (
              <Button variant="ghost" disabled={busy || !current}
                onClick={() => run("/api/auth/recovery-code", { current_password: current }, (r) => setCode(r.recovery_code))}>
                New recovery code
              </Button>
            )}
            <Button type="submit" loading={busy} disabled={next.length < 8}>Change password</Button>
          </div>
        </form>
      )}
    </Modal>
  );
}
