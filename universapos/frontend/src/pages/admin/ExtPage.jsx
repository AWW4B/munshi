import { useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useToast } from "../../context/ToastContext";
import { Spinner, ErrorBanner, EmptyState } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";
import { Modal } from "../../components/ui/Modal";

/**
 * External POS connections: register another shop's database read-only,
 * discover its tables, approve them and browse rows. Nothing here can ever
 * write to the external database.
 */
export default function ExtPage() {
  const toast = useToast();
  const { data, loading, error, refetch } = useResource(
    () => endpoints.listExtConnections(), []);
  const [creating, setCreating] = useState(false);
  const [openId, setOpenId] = useState(null);

  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;
  const connections = data?.items ?? [];

  return (
    <>
      <div className="page-head">
        <h2 className="grow">External POS</h2>
        <Button onClick={() => setCreating(true)}>+ Connect database</Button>
      </div>
      <p className="muted">
        Connect another shop&apos;s database (SQLite file, MySQL or PostgreSQL)
        to look up its records read-only — useful when a second location runs
        its own system. Nothing is ever written to the external database.
      </p>

      {connections.length === 0 ? (
        <EmptyState icon="🔌" title="No connections yet"
                    hint="Register an external database to browse it here." />
      ) : (
        <table className="data-table">
          <thead>
            <tr><th>Name</th><th>Backend</th><th>Status</th><th>Approved tables</th><th>Last sync</th><th /></tr>
          </thead>
          <tbody>
            {connections.map((c) => (
              <tr key={c.id} className="row-click" onClick={() => setOpenId(c.id)}>
                <td>{c.name}</td>
                <td>{c.backend}</td>
                <td>
                  <span className={`tag ${c.status === "ok" || c.status === "discovered" ? "tag--ok" : "tag--danger"}`}>
                    {c.status}
                  </span>
                </td>
                <td>{c.tables}</td>
                <td>{c.last_sync || "—"}</td>
                <td onClick={(e) => e.stopPropagation()}>
                  <Button variant="ghost" size="sm" onClick={() => setOpenId(c.id)}>
                    Tables
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {creating && (
        <NewConnectionDialog
          onClose={() => setCreating(false)}
          onCreated={() => { setCreating(false); refetch(); }}
        />
      )}
      {openId !== null && (
        <ConnectionTablesDialog
          connectionId={openId}
          onClose={() => setOpenId(null)}
        />
      )}
    </>
  );
}

// PART2

function NewConnectionDialog({ onClose, onCreated }) {
  const toast = useToast();
  const [form, setForm] = useState({
    name: "", backend: "sqlite", path: "",
    host: "127.0.0.1", port: "", user: "", password: "", database: "",
  });
  const [busy, setBusy] = useState(false);
  const set = (key) => (event) => setForm((f) => ({ ...f, [key]: event.target.value }));

  const save = async () => {
    setBusy(true);
    try {
      const config = form.backend === "sqlite"
        ? { path: form.path }
        : { host: form.host, port: form.port, user: form.user,
            password: form.password, database: form.database };
      await endpoints.createExtConnection({ name: form.name, backend: form.backend, config });
      toast.success("Connection added — use Test, then Discover");
      onCreated();
    } catch (err) {
      toast.error(err.message);
      setBusy(false);
    }
  };

  return (
    <Modal title="Connect an external database" onClose={onClose}>
      <div className="field-group">
        <label>Name</label>
        <input value={form.name} onChange={set("name")} placeholder="Second branch" />
      </div>
      <div className="field-group">
        <label>Type</label>
        <select value={form.backend} onChange={set("backend")}>
          <option value="sqlite">SQLite file (read-only)</option>
          <option value="mysql">MySQL</option>
          <option value="postgres">PostgreSQL</option>
        </select>
      </div>
      {form.backend === "sqlite" ? (
        <div className="field-group">
          <label>Path to .db file (on this machine)</label>
          <input value={form.path} onChange={set("path")} placeholder="/path/to/otherpos.db" />
        </div>
      ) : (
        <>
          <div className="field-group">
            <label>Host</label>
            <input value={form.host} onChange={set("host")} />
          </div>
          <div className="field-group">
            <label>Port</label>
            <input value={form.port} onChange={set("port")}
                   placeholder={form.backend === "mysql" ? "3306" : "5432"} />
          </div>
          <div className="field-group">
            <label>User</label>
            <input value={form.user} onChange={set("user")} />
          </div>
          <div className="field-group">
            <label>Password</label>
            <input type="password" value={form.password} onChange={set("password")} />
          </div>
          <div className="field-group">
            <label>Database name</label>
            <input value={form.database} onChange={set("database")} />
          </div>
        </>
      )}
      <div className="modal-actions">
        <Button loading={busy} onClick={save} disabled={!form.name}>Add connection</Button>
      </div>
    </Modal>
  );
}

// PART3

function ConnectionTablesDialog({ connectionId, onClose }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [browsing, setBrowsing] = useState(null); // {table, rows, columns}
  const { data, loading, refetch } = useResource(
    () => endpoints.listExtTables(connectionId), [connectionId]);
  const { data: connections } = useResource(() => endpoints.listExtConnections(), []);

  const conn = (connections?.items ?? []).find((c) => c.id === connectionId);
  const act = async (fn, message) => {
    setBusy(true);
    try {
      await fn();
      if (message) toast.success(message);
      refetch();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  };
  const browse = async (tableName) => {
    setBusy(true);
    try {
      const result = await endpoints.browseExtRows(connectionId, tableName, { limit: 50 });
      setBrowsing(result);
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      title={`Tables${conn ? ` — ${conn.name}` : ""}`}
      onClose={() => { setBrowsing(null); onClose(); }}
      wide
    >
      <div className="modal-actions" style={{ justifyContent: "flex-start" }}>
        <Button variant="ghost" loading={busy}
                onClick={() => act(() => endpoints.testExtConnection(connectionId), "Connection OK")}>
          Test
        </Button>
        <Button loading={busy}
                onClick={() => act(() => endpoints.discoverExtConnection(connectionId), "Schema refreshed")}>
          Discover tables
        </Button>
      </div>
      {loading ? <Spinner /> : (
        <table className="data-table">
          <thead>
            <tr><th>Table</th><th>Rows</th><th>Approved</th><th /></tr>
          </thead>
          <tbody>
            {(data?.items ?? []).map((t) => (
              <tr key={t.id}>
                <td>{t.table_name}</td>
                <td>{t.row_count}</td>
                <td>{t.approved ? "✓" : "—"}</td>
                <td className="table-actions">
                  {t.approved && (
                    <Button variant="ghost" size="sm" onClick={() => browse(t.table_name)}>
                      Browse
                    </Button>
                  )}
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={busy}
                    onClick={() => act(
                      () => endpoints.approveExtTable(connectionId, t.table_name, Boolean(t.approved)),
                      t.approved ? "Approval revoked" : "Table approved")}
                  >
                    {t.approved ? "Revoke" : "Approve"}
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {(data?.items ?? []).length === 0 && (
        <p className="muted">Run “Discover tables” to read the external schema.</p>
      )}

      {browsing && (
        <div className="card" style={{ marginTop: 16, maxHeight: 400, overflow: "auto" }}>
          <h4>Preview (read-only, first {browsing.rows.length} rows)</h4>
          <table className="data-table">
            <thead>
              <tr>{browsing.columns.map((c) => <th key={c}>{c}</th>)}</tr>
            </thead>
            <tbody>
              {browsing.rows.map((row, i) => (
                <tr key={i}>
                  {browsing.columns.map((c) => <td key={c}>{String(row[c] ?? "")}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Modal>
  );
}

