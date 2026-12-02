import { useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useToast } from "../../context/ToastContext";
import { useConfirm } from "../../context/ConfirmContext";
import { Button } from "../../components/ui/Button";
import { ErrorBanner, Spinner } from "../../components/ui/Feedback";

/** Today's figures on the website, read only. The Business Owner signs in there with the same username and password. */
export function WebDashboardCard() {
  const toast = useToast();
  const confirm = useConfirm();
  const { data, loading, error, refetch } = useResource(() => endpoints.webDashboard(), []);
  const [busy, setBusy] = useState(false);
  const [password, setPassword] = useState("");

  if (loading && !data) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  const run = async (work, done) => {
    setBusy(true);
    try {
      await work();
      toast.success(done);
      setPassword("");
      await refetch();
    } catch (err) {
      toast.error(err.message);
    }
    setBusy(false);
  };
  const off = async () => {
    if (await confirm({ title: "Turn off the web dashboard?", message: "The website stops showing your figures.", confirmLabel: "Turn off" })) {
      run(endpoints.webDashboardOff, "Web dashboard off");
    }
  };

  return (
    <div className="card settings-card">
      <h3>Web dashboard</h3>
      <p className="muted">
        See today&apos;s figures from anywhere, read only. This computer must be on, with the app open and internet.
      </p>
      {data.on ? (
        <>
          <p>
            On. Go to <strong>{data.address}</strong>, choose Shop owner and sign in as <strong>{data.username}</strong> with your password.
            {" "}{data.connected ? "Connected now." : "Connecting…"}
          </p>
          <Button variant="ghost" loading={busy} onClick={off}>Turn off web dashboard</Button>
        </>
      ) : (
        <form onSubmit={(event) => { event.preventDefault(); run(() => endpoints.webDashboardOn(password), "Web dashboard on"); }}>
          <div className="field-group">
            <label htmlFor="web-password">Your password (to turn it on)</label>
            <input id="web-password" type="password" autoComplete="current-password" required value={password}
              onChange={(event) => setPassword(event.target.value)} />
          </div>
          <Button type="submit" loading={busy}>Turn on web dashboard</Button>
        </form>
      )}
    </div>
  );
}
