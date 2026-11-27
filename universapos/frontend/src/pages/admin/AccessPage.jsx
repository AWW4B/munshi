import { useEffect, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import { useConfirm } from "../../context/ConfirmContext";
import { Spinner, ErrorBanner, EmptyState } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";

const STATES = {
  not_requested: "Not requested", pending: "Waiting for approval", approved: "Approved",
  denied: "Not approved", revoked: "Withdrawn", blocked: "Switched off for this shop",
};
const dollars = (value) => `$${Number(value || 0).toFixed(4)}`;

/** Who may use the assistant: the business is approved once, then each rank lets in the ranks below. */
export default function AccessPage() {
  const { user } = useAuth();
  const [state, setState] = useState(""); // the business's state, as the card above last read it
  if (user?.role === "cashier") {
    return <EmptyState title="Ask your manager" hint="Your manager or the shop owner decides who has the assistant." />;
  }
  return (
    <>
      <div className="page-head"><h2 className="grow">Assistant access</h2></div>
      {user?.role !== "manager" && <Business onState={setState} />}
      <Team businessState={state} />
    </>
  );
}

function Team({ businessState }) {
  const toast = useToast();
  const { data, loading, error, refetch } = useResource(() => endpoints.aiTeam(), [businessState]);
  const [busy, setBusy] = useState(null);
  if (loading && !data) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  const change = async (person) => {
    setBusy(person.id);
    try {
      await endpoints.aiSetTeam(person.id, !person.access);
      toast.success(person.access ? `Removed from ${person.username}` : `Given to ${person.username}`);
      await refetch();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="card">
      <h3>People in this shop</h3>
      {!data.mine ? (
        <p className="muted">You do not have the assistant yourself, so you cannot give it. Ask the shop owner.</p>
      ) : data.state !== "approved" ? (
        <p className="muted">These choices take effect once the business is approved.</p>
      ) : null}
      {data.people.length === 0 ? (
        <EmptyState title="Nobody below your rank" hint="Staff are added under Manage, Staff." />
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Person</th><th>Role</th><th>Assistant</th><th /></tr></thead>
            <tbody>
              {data.people.map((person) => (
                <tr key={person.id}>
                  <td>{person.username}</td>
                  <td><span className="tag">{person.role}</span></td>
                  <td>{person.access ? `Yes, from ${person.given_by}` : "No"}</td>
                  <td>
                    <Button variant="ghost" size="sm" disabled={!data.mine} loading={busy === person.id}
                      aria-label={`${person.access ? "Remove from" : "Give to"} ${person.username}`}
                      onClick={() => change(person)}>
                      {person.access ? "Remove" : "Give"}
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function Business({ onState }) {
  const toast = useToast();
  const confirm = useConfirm();
  const { data, loading, error, refetch } = useResource(() => endpoints.aiBusiness(), []);
  const [invite, setInvite] = useState(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (data?.state) onState(data.state); }, [data?.state, onState]);

  const act = async (work, message) => {
    setBusy(true);
    try {
      const result = await work();
      if (message) toast.success(message);
      await refetch();
      return result;
    } catch (err) {
      toast.error(err.message);
      return null;
    } finally {
      setBusy(false);
    }
  };

  const join = async () => {
    if (!(await confirm({
      title: "Join this business?",
      message: "This shop will use that business's approval, and its assistant usage will be on that business's bill. Your shop data stays on this computer.",
      confirmLabel: "Join",
    }))) return;
    if (await act(() => endpoints.aiJoin(code), "Joined the business")) setCode("");
  };

  if (loading && !data) return <Spinner />;
  if (error) {
    return (
      <div className="card">
        <h3>Your business</h3>
        <ErrorBanner error={error} onRetry={refetch} />
      </div>
    );
  }
  const main = !data.registered || data.main;
  const alone = !data.registered || (data.main && data.shops.length === 1);
  const state = data.registered ? data.state : "not_requested";

  return (
    <div className="card">
      <h3>Your business{data.registered ? `: ${data.name}` : ""}</h3>
      <p role="status">
        Assistant: <strong>{STATES[state] ?? state}</strong>
        {data.registered && !data.main && " (this shop belongs to the business; its approval covers you)"}
      </p>
      {["not_requested", "denied", "revoked"].includes(state) && main && (
        <Button loading={busy} onClick={() => act(() => endpoints.aiRequestAccess(), "Request sent")}>
          Request access
        </Button>
      )}

      {data.registered && (
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Shop</th><th>AI calls</th><th>Cost</th><th>Assistant</th></tr></thead>
            <tbody>
              {data.shops.map((shop) => (
                <tr key={shop.id}>
                  <td>{shop.name}{shop.main ? " (main shop)" : ""}{shop.id === data.this_shop ? " · this computer" : ""}</td>
                  <td>{shop.calls}</td>
                  <td>{dollars(shop.cost_usd)}</td>
                  <td>
                    {shop.main ? "Always, when approved" : data.main ? (
                      <Button variant="ghost" size="sm" disabled={busy}
                        aria-label={`${shop.allowed ? "Switch off" : "Switch on"} ${shop.name}`}
                        onClick={() => act(() => endpoints.aiAllowShop(shop.id, !shop.allowed), "Saved")}>
                        {shop.allowed ? "On · switch off" : "Off · switch on"}
                      </Button>
                    ) : shop.allowed ? "On" : "Off"}
                  </td>
                </tr>
              ))}
              {data.total && data.shops.length > 1 && (
                <tr>
                  <td><strong>Whole business</strong></td>
                  <td><strong>{data.total.calls}</strong></td>
                  <td><strong>{dollars(data.total.cost_usd)}</strong></td>
                  <td />
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {data.registered && data.main && (
        <p>
          <Button variant="ghost" loading={busy} onClick={async () => setInvite(await act(() => endpoints.aiInvite()))}>
            Add another shop
          </Button>
          {invite && (
            <span role="status">
              {" "}On the other shop&apos;s computer, open Assistant access and enter <code>{invite.code}</code>.
              It works once, for {Math.round(invite.expires_in / 60)} minutes.
            </span>
          )}
        </p>
      )}
      {alone && (
        <div className="filters">
          <label>
            Is this a branch of an existing business? Enter its code
            <input value={code} onChange={(event) => setCode(event.target.value)} autoComplete="off" />
          </label>
          <Button variant="ghost" disabled={!code.trim()} loading={busy} onClick={join}>Join business</Button>
        </div>
      )}
    </div>
  );
}
