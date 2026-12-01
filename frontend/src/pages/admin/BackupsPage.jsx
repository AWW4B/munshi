import { useEffect, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useToast } from "../../context/ToastContext";
import { useConfirm } from "../../context/ConfirmContext";
import { Spinner, ErrorBanner } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";
import { formatDateTime } from "../../lib/format";
import { RowMenu } from "../../components/ui/RowMenu";

const EXPORTS = [
  ["sales", "Sales"], ["sale-lines", "Sale lines"], ["payments", "Payments"], ["products", "Products and stock"],
  ["stock-movements", "Stock movements"], ["customers", "Customers"], ["suppliers", "Suppliers"],
  ["purchases", "Purchases"], ["expenses", "Expenses"], ["income", "Other income"],
];
// the kinds of copy in everyday words
const KINDS = { manual: "Made by you", daily: "Daily, automatic", "auto-schema": "Before a list changed",
  "pre-restore": "Safety copy before a restore" };
const kindName = (kind) => KINDS[kind] ?? String(kind).replace(/[-_]/g, " ");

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
      message: "Adds a full sample shop: about 50 products, 24 customers, 8 suppliers and 45 days of sales, buying and expenses. Only possible on an empty shop.",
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
      <section>
        <h3>Export to a spreadsheet</h3>
        <p className="muted">CSV files saved to this computer. They cannot be restored; use a backup for that.</p>
        <RowMenu label="Choose what to export" text="Export to spreadsheet">
          {EXPORTS.map(([kind, label]) => <a key={kind} href={`/api/export/${kind}.csv`} download>{label}</a>)}
        </RowMenu>
      </section>
      <div className="card">
        <h3>Move this shop to another computer</h3>
        <p className="muted">
          Download everything (database, uploaded files and settings) as one file. Restoring such a file
          replaces all the data on this computer.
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
      message: `The copy made ${formatDateTime(backup.created_at)} replaces today’s data. A safety copy of today is taken first.`,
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
        <div className="grow">
          <h2>Backup &amp; data</h2>
          <div className="page-head__sub">
            {backups[0] ? `Last backup ${formatDateTime(backups[0].created_at)}` : "No backup yet"}
          </div>
        </div>
        <Button onClick={createNow}>Back up now</Button>
      </div>
      {backups.length > 0 && (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>Copy made</th><th>Why</th><th className="num">Size</th><th aria-label="Actions" /></tr>
            </thead>
            <tbody>
              {backups.map((backup) => (
                <tr key={backup.filename}>
                  <td title={backup.filename}>{formatDateTime(backup.created_at)}</td>
                  <td>{kindName(backup.kind)}</td>
                  <td className="num">{Math.round(Number(backup.size ?? backup.size_bytes ?? 0) / 1024).toLocaleString("en-US")} KB</td>
                  <td className="num">
                    <RowMenu label={`More for ${backup.filename}`}>
                      <a href={`/api/backups/${encodeURIComponent(backup.filename)}/download`} download>Download</a>
                      <button type="button" className="bad-text" onClick={() => restore(backup)}>Restore</button>
                    </RowMenu>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <ShopData />
    </>
  );
}
