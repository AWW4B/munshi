import { useState } from "react";
import { endpoints } from "../api/endpoints";
import { useResource } from "../hooks/useResource";
import { useSettings } from "../context/SettingsContext";
import { useToast } from "../context/ToastContext";
import { useConfirm } from "../context/ConfirmContext";
import { Spinner, ErrorBanner } from "../components/ui/Feedback";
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
  const [moving, setMoving] = useState(false);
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
  const closed = data.items.filter((s) => s.status === "closed");
  const difference = mine && counted !== "" ? Math.round((Number(counted) - mine.expected) * 100) / 100 : null;
  const verdict = (value) => (value === 0 ? "Matches" : value < 0 ? `Short by ${money(-value)}` : `Over by ${money(value)}`);

  const cash = (direction) => act(async () => {
    await endpoints.moveCash(mine.id, { ...move, amount: Number(move.amount), direction, idempotency_key: key });
    setMove({ amount: "", reason: "" });
    setMoving(false);
    setKey(crypto.randomUUID());
  }, direction === "in" ? "Cash added" : "Cash taken out");

  const close = async () => {
    if (counted === "") {
      toast.error("Count the drawer and enter the amount.");
      return;
    }
    if (!(await confirm({ title: "Close the shift?", message: `Counted: ${money(Number(counted))}. ${verdict(difference)}. This cannot be changed afterwards.`, confirmLabel: "Close shift" }))) return;
    await act(async () => { await endpoints.closeShift(mine.id, { closing_cash: Number(counted) }); setCounted(""); }, "Shift closed");
  };

  return (
    <>
      <div>
        <h2>{mine ? `Drawer should hold ${money(mine.expected)}` : "Your shift is not open"}</h2>
        {mine && <p className="page-subtitle">Open since {formatDateTime(mine.opened_at)}</p>}
      </div>
      {!mine ? (
        <div className="range">
          <label>Starting cash<input type="number" min="0" step="0.01" aria-label="Starting cash" value={opening} onChange={(e) => setOpening(e.target.value)} /></label>
          <Button loading={busy} disabled={opening === ""} onClick={() => act(async () => { await endpoints.openShift({ opening_float: Number(opening) }); setOpening(""); }, "Shift opened")}>Open shift</Button>
        </div>
      ) : (
        <div className="halves">
          <section>
            <dl className="statement" role="status">
              <div><dt>Starting cash</dt><dd>{money(mine.opening_float)}</dd></div>
              {mine.moves.map((m) => (
                <div key={m.kind}><dt>{MOVE_NAMES[m.kind] ?? m.kind}</dt><dd>{money(m.amount)}</dd></div>
              ))}
              <div className="total"><dt>Should be in the drawer</dt><dd>{money(mine.expected)}</dd></div>
            </dl>
            <p className="muted small">Money recorded before this shift opened is not counted here.</p>
            {!moving ? <Button variant="ghost" onClick={() => setMoving(true)}>Add or take cash</Button> : (
              <div className="range">
                <label>Cash amount<input type="number" min="0" step="0.01" aria-label="Cash amount" autoFocus value={move.amount} onChange={(e) => setMove((m) => ({ ...m, amount: e.target.value }))} /></label>
                <label>Reason<input aria-label="Reason" value={move.reason} onChange={(e) => setMove((m) => ({ ...m, reason: e.target.value }))} /></label>
                <Button variant="ghost" loading={busy} onClick={() => cash("in")}>Add cash</Button>
                <Button variant="ghost" loading={busy} onClick={() => cash("out")}>Take cash out</Button>
                <button type="button" className="link-btn" onClick={() => setMoving(false)}>Close</button>
              </div>
            )}
          </section>
          <section className="card">
            <h3>Count and close</h3>
            <div className="range">
              <label>Counted cash<input type="number" min="0" step="0.01" aria-label="Counted cash" value={counted} onChange={(e) => setCounted(e.target.value)} /></label>
              <Button loading={busy} onClick={close}>Close shift</Button>
            </div>
            <p role="status" className={difference === null ? "muted" : difference === 0 ? "money-good" : "money-bad"}>
              {difference === null ? "Type what you counted to compare." : verdict(difference)}
            </p>
          </section>
        </div>
      )}
      <section>
        <h3>Past shifts</h3>
        {closed.length === 0 ? <p className="muted">No closed shifts yet.</p> : (
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>Person</th><th>Opened</th><th>Closed</th><th className="num">Expected</th><th className="num">Counted</th><th className="num">Difference</th></tr></thead>
              <tbody>
                {closed.map((s) => (
                  <tr key={s.id}>
                    <td>{s.username}</td>
                    <td>{formatDateTime(s.opened_at)}</td>
                    <td>{formatDateTime(s.closed_at)}</td>
                    <td className="num">{money(s.expected)}</td>
                    <td className="num">{money(s.closing_cash)}</td>
                    <td className={`num ${s.variance ? "money-bad" : "muted"}`}>{verdict(s.variance)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
