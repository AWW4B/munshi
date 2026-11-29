import { useEffect, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useToast } from "../../context/ToastContext";
import { useConfirm } from "../../context/ConfirmContext";
import { Spinner, ErrorBanner } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";
import { formatDateTime } from "../../lib/format";

const EXPORTS = [
  ["sales", "Sales"], ["sale-lines", "Sale lines"], ["payments", "Payments"], ["products", "Products and stock"],
  ["stock-movements", "Stock movements"], ["customers", "Customers"], ["suppliers", "Suppliers"],
  ["purchases", "Purchases"], ["expenses", "Expenses"],
];

/** Practice data for an empty shop, and moving the whole shop to another computer. */
function ShopData() {
  const toast = useToast();
  const confirm = useConfirm();
  const [setup, setSetup] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { endpoints.setupStatus().then(setSetup).catch(() => setSetup(null)); }, []);

  const loadDemo = async () => {
    if (!(await confirm({
      title: "Load demo data?",
      message: "Adds 5 sample products, 3 customers and a few days of sales. Only possible on an empty business.",
      confirmLabel: "Load demo data",
    }))) return;
    setBusy(true);
    try {
      const result = await endpoints.loadDemoData();
      toast.success(`Demo data loaded: ${result.products} products, ${result.sales} sales`);
      setSetup(await endpoints.setupStatus());
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  };

  const restorePackage = async (file) => {
    if (!(await confirm({
      title: "Restore business package?",
      message: "This REPLACES the current database and files with the ones in the package. A safety backup of the current data is taken first. Restart the app afterwards.",
      confirmLabel: "Restore package",
      danger: true,
    }))) return;
    setBusy(true);
    try {
      const result = await endpoints.restorePackage(file);
      toast.success("Package restored. Please restart the application." +
        (result.files_restored ? ` (${result.files_restored} file(s))` : ""));
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className="card">
        <h3>Export records</h3>
        <p className="muted">Spreadsheet files (CSV) saved to this computer. They cannot be restored; use a backup for that.</p>
        {EXPORTS.map(([kind, label]) => (
          <a key={kind} className="btn btn--ghost export-link" href={`/api/export/${kind}.csv`} download>{label}</a>
        ))}
      </div>
      <div className="card">
        <h3>Move this shop to another computer</h3>
        <p className="muted">
          Download everything (database, uploaded files and settings) as one file, or restore such a file here.
        </p>
        {/* cookie-authenticated download: the session cookie is sent automatically */}
        <a className="btn btn--ghost" href={endpoints.packageUrl}>Download package (.zip)</a>{" "}
        <label className="btn btn--ghost">
          Restore package…
          <input type="file" accept=".zip" className="visually-hidden" disabled={busy}
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) restorePackage(file);
              event.target.value = "";
            }} />
        </label>
      </div>
      {setup?.first_run && (
        <div className="card">
          <h3>Practice data</h3>
          <p className="muted">This shop is empty. Sample products, customers and sales let you try it out.</p>
          <Button loading={busy} onClick={loadDemo}>Load demo data</Button>
        </div>
      )}
    </>
  );
}

export default function BackupsPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const { data, loading, error, refetch } = useResource(
    (signal) => endpoints.listBackups({ signal }),
    [],
  );

  const createNow = async () => {
    try {
      await endpoints.createBackup();
      toast.success("Backup created");
      refetch();
    } catch (err) {
      toast.error(err.message);
    }
  };

  const restore = async (backup) => {
    if (!(await confirm({
      title: "Restore backup?",
      message: `"${backup.filename}" replaces the current database. A safety snapshot is taken first.`,
      confirmLabel: "Restore",
      danger: true,
    }))) return;
    try {
      await endpoints.restoreBackup(backup.filename);
      toast.success("Restored — reload the page");
    } catch (err) {
      toast.error(err.message);
    }
  };

  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  const backups = data?.items ?? data?.backups ?? [];

  return (
    <>
      <div className="page-head">
        <h2 className="grow">Backup &amp; data</h2>
        <Button onClick={createNow}>Create backup now</Button>
      </div>
      <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr><th>File</th><th>Kind</th><th>Created</th><th>Size</th><th /></tr>
        </thead>
        <tbody>
          {backups.map((backup) => (
            <tr key={backup.filename}>
              <td>{backup.filename}</td>
              <td>{backup.kind}</td>
              <td>{formatDateTime(backup.created_at)}</td>
              <td>{Math.round(Number(backup.size ?? backup.size_bytes ?? 0) / 1024).toLocaleString()} KB</td>
              <td><div className="table-actions">
                <Button variant="ghost" size="sm" onClick={() => restore(backup)}>
                  Restore
                </Button>
                <a
                  className="text-link"
                  href={`/api/backups/${encodeURIComponent(backup.filename)}/download`}
                  download
                >
                  download
                </a>
              </div></td>
            </tr>
          ))}
        </tbody>
      </table>
      </div>
      <ShopData />
    </>
  );
}
