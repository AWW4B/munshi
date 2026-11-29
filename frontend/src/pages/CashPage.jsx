import { useState } from "react";
import { endpoints } from "../api/endpoints";
import { useResource } from "../hooks/useResource";
import { useSettings } from "../context/SettingsContext";
import { useToast } from "../context/ToastContext";
import { useConfirm } from "../context/ConfirmContext";
import { Spinner, ErrorBanner, EmptyState } from "../components/ui/Feedback";
import { Button } from "../components/ui/Button";
import { formatDateTime } from "../lib/format";
import { MOVE_NAMES } from "../components/ui/MethodSelect";

/** The cash drawer: open a shift with starting cash, record cash in and out, count and close. */
export default function CashPage() {
  const { money } = useSettings();
  const toast = useToast();
  const confirm = useConfirm();
  const { data, loading, error, refetch } = useResource(() => endpoints.shifts(), []);
  const [opening, setOpening] = useState("");
  const [move, setMove] = useState({ amount: "", reason: "" });
  const [counted, setCounted] = useState("");
  const [busy, setBusy] = useState(false);
  const [key, setKey] = useState(() => crypto.randomUUID());

  const act = async (work, message) => {
    setBusy(true);
    try {
      await work();
      toast.success(message);
      await refetch();
    } catch (err) {
      toast.error(err.message);
    }
    setBusy(false);
  };

  if (loading && !data) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;
  const mine = data.mine;

  const cash = (direction) => act(async () => {
    await endpoints.moveCash(mine.id, { ...move, amount: Number(move.amount), direction, idempotency_key: key });
    setMove({ amount: "", reason: "" });
    setKey(crypto.randomUUID());
  }, direction === "in" ? "Cash added" : "Cash taken out");

  const close = async () => {
    if (counted === "") {
      toast.error("Count the drawer and enter the amount.");
      return;
    }
    if (!(await confirm({ title: "Close the shift?", message: `Counted: ${money(Number(counted))}. This cannot be changed afterwards.`, confirmLabel: "Close shift" }))) return;
    await act(async () => { await endpoints.closeShift(mine.id, { closing_cash: Number(counted) }); setCounted(""); }, "Shift closed");
  };

  return (
    <>
      <div className="page-head"><h2 className="grow">Cash drawer</h2></div>
      {!mine ? (
        <div className="card">
          <h3>Your shift is not open</h3>
          <div className="filters">
            <label>Starting cash<input type="number" min="0" step="0.01" aria-label="Starting cash" value={opening} onChange={(e) => setOpening(e.target.value)} /></label>
            <Button loading={busy} disabled={opening === ""} onClick={() => act(async () => { await endpoints.openShift({ opening_float: Number(opening) }); setOpening(""); }, "Shift opened")}>Open shift</Button>
          </div>
        </div>
      ) : (
        <div className="card">
          <h3>Open since {formatDateTime(mine.opened_at)}</h3>
          <p role="status">Expected in the drawer: <strong>{money(mine.expected)}</strong></p>
          <ul>
            <li>Starting cash: {money(mine.opening_float)}</li>
            {mine.moves.map((m) => <li key={m.kind}>{MOVE_NAMES[m.kind] ?? m.kind}: {money(m.amount)}</li>)}
          </ul>
          <div className="filters">
            <label>Cash amount<input type="number" min="0" step="0.01" aria-label="Cash amount" value={move.amount} onChange={(e) => setMove((m) => ({ ...m, amount: e.target.value }))} /></label>
            <label>Reason<input aria-label="Reason" value={move.reason} onChange={(e) => setMove((m) => ({ ...m, reason: e.target.value }))} /></label>
            <Button variant="ghost" loading={busy} onClick={() => cash("in")}>Add cash</Button>
            <Button variant="ghost" loading={busy} onClick={() => cash("out")}>Take cash out</Button>
          </div>
          <div className="filters">
            <label>Counted cash<input type="number" min="0" step="0.01" aria-label="Counted cash" value={counted} onChange={(e) => setCounted(e.target.value)} /></label>
            <Button loading={busy} onClick={close}>Close shift</Button>
          </div>
        </div>
      )}
      {data.items.filter((s) => s.status === "closed").length === 0 ? <EmptyState title="No closed shifts yet" /> : (
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Person</th><th>Opened</th><th>Closed</th><th>Expected</th><th>Counted</th><th>Difference</th></tr></thead>
            <tbody>
              {data.items.filter((s) => s.status === "closed").map((s) => (
                <tr key={s.id}>
                  <td>{s.username}</td>
                  <td>{formatDateTime(s.opened_at)}</td>
                  <td>{formatDateTime(s.closed_at)}</td>
                  <td>{money(s.expected)}</td>
                  <td>{money(s.closing_cash)}</td>
                  <td>
                    <span className={`tag ${s.variance < 0 ? "tag--danger" : "tag--ok"}`}>
                      {s.variance === 0 ? "exact" : s.variance < 0 ? `short ${money(-s.variance)}` : `over ${money(s.variance)}`}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
