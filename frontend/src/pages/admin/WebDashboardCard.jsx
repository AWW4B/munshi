import { useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useToast } from "../../context/ToastContext";
import { useConfirm } from "../../context/ConfirmContext";
import { Button } from "../../components/ui/Button";
import { ErrorBanner, Spinner } from "../../components/ui/Feedback";

/** The private link to the Owner's read-only figures on the website. */
export function WebDashboardCard() {
  const toast = useToast();
  const confirm = useConfirm();
  const { data, loading, error, refetch } = useResource(() => endpoints.webDashboard(), []);
  const [busy, setBusy] = useState(false);

  if (loading && !data) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  const run = async (work, done) => {
    setBusy(true);
    try {
      await work();
      toast.success(done);
      await refetch();
    } catch (err) {
      toast.error(err.message);
    }
    setBusy(false);
  };
  const renew = async () => {
    if (await confirm({ title: "Make a new link?", message: "Every device using the old link stops seeing your figures.", confirmLabel: "New link" })) {
      run(endpoints.webDashboardOn, "New link made");
    }
  };

  const off = async () => {
    if (await confirm({ title: "Turn off the web dashboard?", message: "Every link stops showing your figures.", confirmLabel: "Turn off" })) {
      run(endpoints.webDashboardOff, "Web dashboard off");
    }
  };

  return (
    <div className="card settings-card">
      <h3>Web dashboard</h3>
      <p className="muted">
        See today&apos;s figures from anywhere, read only. They travel encrypted with a key only your link holds.
        This computer must be on, with the app open and internet.
      </p>
      {data.on ? (
        <>
          <img src={data.qr} alt="QR code of your private dashboard link" width="180" height="180" />
          <div className="field-group">
            <label htmlFor="web-link">Your private link</label>
            <input id="web-link" readOnly value={data.link} onFocus={(event) => event.target.select()} />
          </div>
          <p className="muted">
            Anyone who has this link can see your figures. {data.connected ? "Connected now." : "Connecting…"}
          </p>
          <Button onClick={() => navigator.clipboard.writeText(data.link).then(
            () => toast.success("Link copied"), () => toast.error("Select the link and copy it."))}>Copy link</Button>{" "}
          <Button variant="ghost" loading={busy} onClick={renew}>New link</Button>{" "}
          <Button variant="ghost" loading={busy} onClick={off}>
            Turn off web dashboard
          </Button>
        </>
      ) : (
        <Button loading={busy} onClick={() => run(endpoints.webDashboardOn, "Web dashboard on")}>Turn on web dashboard</Button>
      )}
    </div>
  );
}
