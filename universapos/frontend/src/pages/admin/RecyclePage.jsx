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
      await endpoints.restoreRecycleItem(item);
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
      <div>
        <h2>Recycle bin</h2>
        <p className="page-subtitle">Removed products, people and lists wait here until you restore them.</p>
      </div>
      {items.length === 0 ? (
        <p className="muted">Nothing has been removed.</p>
      ) : (
        <table className="data-table">
          <thead>
            <tr><th>Name</th><th>Kind</th><th>Removed</th><th /></tr>
          </thead>
          <tbody>
            {items.map((item, index) => (
              <tr key={index}>
                <td>{item.label}</td>
                <td>{String(item.kind).replace(/_/g, " ")}</td>
                <td>{formatDateTime(item.when)}</td>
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
