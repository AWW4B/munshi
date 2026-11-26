import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { Spinner, ErrorBanner } from "../../components/ui/Feedback";
import { formatDateTime } from "../../lib/format";

export default function AuditPage() {
  const { data, loading, error, refetch } = useResource(
    () => endpoints.listAudit({ page_size: 100 }),
    [],
  );

  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  return (
    <>
      <h2>Audit log</h2>
      <table className="data-table">
        <thead>
          <tr><th>When</th><th>User</th><th>Action</th><th>Entity</th></tr>
        </thead>
        <tbody>
          {(data?.items ?? []).map((entry, index) => (
            <tr key={index}>
              <td>{formatDateTime(entry.created_at)}</td>
              <td>{entry.username}</td>
              <td>{entry.action}</td>
              <td className="muted">{entry.entity} #{entry.entity_id}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
