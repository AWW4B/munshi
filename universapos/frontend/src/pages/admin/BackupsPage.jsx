import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useToast } from "../../context/ToastContext";
import { useConfirm } from "../../context/ConfirmContext";
import { Spinner, ErrorBanner } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";
import { formatDateTime } from "../../lib/format";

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
        <h2 className="grow">Backups</h2>
        <Button onClick={createNow}>Create backup now</Button>
      </div>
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
              <td>{Math.round(Number(backup.size_bytes ?? backup.size ?? 0) / 1024).toLocaleString()} KB</td>
              <td className="table-actions">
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
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
