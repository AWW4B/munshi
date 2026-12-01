import { useEffect, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useToast } from "../../context/ToastContext";
import { useConfirm } from "../../context/ConfirmContext";
import { Modal } from "../../components/ui/Modal";
import { Button } from "../../components/ui/Button";
import { Spinner, ErrorBanner, EmptyState } from "../../components/ui/Feedback";
import { formatDateTime } from "../../lib/format";

/** Pair a phone by QR code, and remove phones. A paired phone needs no sign-in. */
// least access first
const ACCESS = ["cashier", "manager", "owner", "business_owner"];

export default function PhonesPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const { data, loading, error, refetch } = useResource(() => endpoints.phones(), []);
  const [userId, setUserId] = useState("");
  const [pairing, setPairing] = useState(null);
  const [opening, setOpening] = useState(false);

  if (loading && !data) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  const open = async () => {
    setOpening(true);
    try {
      setPairing(await endpoints.openPairing(Number(userId)));
    } catch (err) {
      toast.error(err.message);
    } finally {
      setOpening(false);
    }
  };

  const revoke = async (phone) => {
    if (!(await confirm({
      title: "Remove this phone?",
      message: `"${phone.label}" will lose access to the shop at once.`,
      confirmLabel: "Remove",
      danger: true,
    }))) return;
    try {
      await endpoints.revokePhone(phone.id);
      toast.success("Phone removed");
      refetch();
    } catch (err) {
      toast.error(err.message);
    }
  };

  return (
    <>
      <h2>Phones</h2>
      <div className="range">
        <label>Who will use this phone?
          <select aria-label="The phone will act as" value={userId} onChange={(event) => setUserId(event.target.value)}>
            <option value="">Choose a person</option>
            {[...data.users].sort((a, b) => ACCESS.indexOf(a.role) - ACCESS.indexOf(b.role)).map((u) => (
              <option key={u.id} value={u.id}>{`${u.username} (${u.role.replace("_", " ")})`}</option>
            ))}
          </select>
        </label>
        <Button onClick={open} loading={opening} disabled={!userId}>Show pairing code</Button>
      </div>
      <p className="muted">The phone can do whatever that person can do.</p>
      <details>
        <summary>Cannot connect?</summary>
        <ul>
          <li>Keep this computer on, with the app open.</li>
          <li>On the shop Wi-Fi a phone connects without internet. From mobile data or another network, both need internet.</li>
          <li>After pairing without internet, open the phone app once on the shop Wi-Fi while this computer is online.</li>
          <li>If Windows asks about network access, allow Universal POS System on private networks.</li>
        </ul>
      </details>
      {data.items.some((phone) => !phone.revoked_at) && (
        <p role="status">
          Access from outside the shop: <strong>{data.relay ? "online" : "offline"}</strong>
          {!data.relay && " (phones still work on the shop Wi-Fi)"}{" "}
          <Button variant="ghost" size="sm" onClick={refetch}>Check again</Button>
        </p>
      )}
      {data.items.length === 0 ? (
        <EmptyState title="No phones paired yet." />
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Phone</th><th>Acts as</th><th>Paired</th><th>Last seen</th><th /></tr></thead>
            <tbody>
              {data.items.map((phone) => (
                <tr key={phone.id}>
                  <td>{phone.label}</td>
                  <td>{phone.username}</td>
                  <td>{formatDateTime(phone.created_at)}</td>
                  <td>{phone.last_seen ? formatDateTime(phone.last_seen) : "never"}</td>
                  <td>
                    {phone.revoked_at ? <span className="tag tag--danger">removed</span>
                      : <Button variant="ghost" size="sm" onClick={() => revoke(phone)}>Remove</Button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {pairing && (
        <PairingDialog pairing={pairing} onClose={() => { setPairing(null); refetch(); }} />
      )}
    </>
  );
}

function PairingDialog({ pairing, onClose }) {
  const [state, setState] = useState({ state: "waiting", expires_in: pairing.expires_in });

  // The code lives only while this window is open.
  useEffect(() => {
    let live = true;
    const timer = setInterval(() => {
      endpoints.watchPairing(pairing.pairing_id).then((s) => live && setState(s), () => {});
    }, 2000);
    return () => {
      live = false;
      clearInterval(timer);
      endpoints.closePairing(pairing.pairing_id).catch(() => {});
    };
  }, [pairing.pairing_id]);

  return (
    <Modal title="Pair a phone" onClose={onClose}>
      {state.state === "paired" ? (
        <p role="status"><strong>Paired:</strong> {state.device.label}</p>
      ) : state.state === "waiting" ? (
        <>
          <p>In the Universal POS app on the phone, press <strong>Scan the code on the computer</strong>.</p>
          {/* the SVG is generated on this computer by the shop server */}
          <div className="pair-qr" dangerouslySetInnerHTML={{ __html: pairing.qr }} />
          <p role="status">Valid for {state.expires_in} seconds. It works once.</p>
          <details>
            <summary>The phone cannot scan?</summary>
            <p>Address: <code>{pairing.addresses.join(", ") || "no network found"}</code></p>
            <p>Pairing code: <code>{pairing.code}</code></p>
            <p>Check code: <code>{pairing.check_code}</code></p>
          </details>
          {!pairing.remote && (
            <p className="muted">The internet is not reachable: pair on the same Wi-Fi.</p>
          )}
        </>
      ) : (
        <p role="status">This code has {state.state === "expired" ? "expired" : "been closed"}. Show a new one.</p>
      )}
      <div className="modal-actions"><Button variant="ghost" onClick={onClose}>Close</Button></div>
    </Modal>
  );
}
