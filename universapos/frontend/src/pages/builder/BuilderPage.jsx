import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { Spinner, ErrorBanner, EmptyState } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";
import { count } from "../../lib/format";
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
        <h2 className="grow">Your lists</h2>
        <Button variant="ghost" onClick={() => setDescribing(true)}>Describe it to the assistant</Button>
        <Button onClick={() => setCreating(true)}>New list</Button>
      </div>
      <p className="muted">Lists you design yourself. Every change is backed up and recorded.</p>

      {tables.length === 0 ? (
        <EmptyState title="No lists yet." hint="Make one for repairs, deliveries or members." />
      ) : (
        <div className="figures">
          {tables.map((table) => (
            <button key={table.id} type="button" className="figure figure--button"
              onClick={() => navigate(`/builder/${table.id}`)}>
              <span className="figure__value">{table.name}</span>
              <span className="figure__note">
                {count(table.record_count, "record")} · {count(table.fields.length, "field")}
              </span>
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
