import { useEffect, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useToast } from "../../context/ToastContext";
import { useSettings } from "../../context/SettingsContext";
import { Spinner, ErrorBanner, EmptyState } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";
import { WebDashboardCard } from "./WebDashboardCard";

/**
 * Owner-only business management (cloud / multi-tenant only).
 * Renaming the current business also updates its shop name on the topbar
 * and receipts.
 */
export default function BusinessPage() {
  const toast = useToast();
  const { setSettings } = useSettings();
  const { data, loading, error, refetch } = useResource(
    () => endpoints.listBusinesses(), [],
  );

  const [name, setName] = useState("");
  const [newName, setNewName] = useState("");
  const [savingName, setSavingName] = useState(false);
  const [adding, setAdding] = useState(false);

  useEffect(() => {
    if (!data) return;
    const current = (data.items ?? []).find((b) => b.id === data.current);
    setName(current?.name ?? "");
  }, [data]);

  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  const items = data?.items ?? [];

  const saveName = async () => {
    if (!name.trim()) { toast.error("Business name is required."); return; }
    setSavingName(true);
    try {
      await endpoints.renameBusiness(data.current, name.trim());
      setSettings(await endpoints.getSettings()); // shop_name follows
      toast.success("Business renamed");
      refetch();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setSavingName(false);
    }
  };

  const addBusiness = async () => {
    if (!newName.trim()) { toast.error("Business name is required."); return; }
    setAdding(true);
    try {
      await endpoints.createBusiness({ name: newName.trim() });
      setNewName("");
      toast.success("Business created");
      refetch();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setAdding(false);
    }
  };

  return (
    <>
      <div className="page-head">
        <h2 className="grow">Business</h2>
      </div>

      <div className="card settings-card">
        <h3>Shop / business name</h3>
        <p className="muted">
          Renaming updates the shop name on the topbar and receipts.
        </p>
        <div className="field-group">
          <label>Name</label>
          <input value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <Button loading={savingName} onClick={saveName}>Save name</Button>
      </div>

      <div className="card settings-card">
        <h3>All businesses</h3>
        {items.length === 0 ? (
          <EmptyState title="No businesses" />
        ) : (
          <table className="data-table">
            <thead>
              <tr><th>ID</th><th>Name</th><th>Created</th></tr>
            </thead>
            <tbody>
              {items.map((b) => (
                <tr key={b.id}>
                  <td>{b.id}</td>
                  <td>{b.id === data.current ? `${b.name} (yours)` : b.name}</td>
                  <td>{b.created_at}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <div className="field-group">
          <label>Add business</label>
          <input
            value={newName}
            placeholder="e.g. Branch 2"
            onChange={(e) => setNewName(e.target.value)}
          />
        </div>
        <Button loading={adding} onClick={addBusiness}>+ Add business</Button>
      </div>
      <WebDashboardCard />
    </>
  );
}
