import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { Spinner, ErrorBanner, EmptyState } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";
import { CreateListDialog } from "./CreateListDialog";
import { DescribeListDialog } from "./DescribeListDialog";

/** Owner landing page for the Business Builder. */
export default function BuilderPage() {
  const navigate = useNavigate();
  const [creating, setCreating] = useState(false);
  const [describing, setDescribing] = useState(false);
  const { data, loading, error, refetch } = useResource(() => endpoints.listTables(), []);

  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  const tables = data?.tables ?? [];

  return (
    <>
      <div className="page-head">
        <h2 className="grow">Business Builder</h2>
        <Button variant="ghost" onClick={() => setDescribing(true)}>Describe it to the assistant</Button>
        <Button onClick={() => setCreating(true)}>+ Create a list</Button>
      </div>
      <p className="muted">
        Create your own lists (tables) and fields. Every change is backed up and
        audited automatically.
      </p>

      {tables.length === 0 ? (
        <EmptyState
          icon="🧩"
          title="No lists yet"
          hint="Create your first list — e.g. Vehicles, Jobs or Members."
        />
      ) : (
        <div className="stat-grid">
          {tables.map((table) => (
            <button
              key={table.id}
              className="card list-card"
              onClick={() => navigate(`/builder/${table.id}`)}
            >
              <h4>
                <span className="color-dot" style={{ background: table.color }} />
                {table.name}
              </h4>
              <div className="muted">
                {table.fields.length} fields · {table.record_count} records
              </div>
            </button>
          ))}
        </div>
      )}

      {describing && <DescribeListDialog onClose={() => setDescribing(false)} onCreated={() => { setDescribing(false); refetch(); }} />}
      {creating && (
        <CreateListDialog
          fieldTypes={data?.field_types ?? {}}
          onClose={() => setCreating(false)}
          onCreated={(table) => {
            refetch();
            if (table) {
              setCreating(false);
              navigate(`/lists/${table.tname}`);
            }
            // template apply keeps the dialog open so more can be added
          }}
        />
      )}
    </>
  );
}
