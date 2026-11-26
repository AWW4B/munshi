import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useToast } from "../../context/ToastContext";
import { Spinner, ErrorBanner, EmptyState } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";
import { formatDateTime } from "../../lib/format";

export default function RecyclePage() {
  const toast = useToast();
  const { data, loading, error, refetch } = useResource(() => endpoints.listRecycle(), []);

  const restore = async (item) => {
    try {
      await endpoints.restoreRecycleItem(item.restore_url);
      toast.success("Restored");
      refetch();
    } catch (err) {
      toast.error(err.message);
    }
  };

  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  const items = data?.items ?? [];

  return (
    <>
      <h2>Recycle bin</h2>
      {items.length === 0 ? (
        <EmptyState icon="🗑" title="Recycle bin is empty" />
      ) : (
        <table className="data-table">
          <thead>
            <tr><th>Kind</th><th>Label</th><th>Archived at</th><th /></tr>
          </thead>
          <tbody>
            {items.map((item, index) => (
              <tr key={index}>
                <td>{item.kind}</td>
                <td>{item.label}</td>
                <td>{formatDateTime(item.archived_at)}</td>
                <td>
                  <Button variant="ghost" size="sm" onClick={() => restore(item)}>
                    Restore
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
