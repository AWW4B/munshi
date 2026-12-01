import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { Spinner, ErrorBanner } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";
import { formatCell, formatDateTime } from "../../lib/format";
import { RecordFormDialog } from "./RecordFormDialog";
import { showValue } from "./show";

const DID = { create: "Created", update: "Changed", archive: "Removed", restore: "Brought back", import: "Imported" };

/** Read-only record view with links to related records and a change history. */
export default function RecordDetailPage() {
  const { tname, recordId } = useParams();
  const [editing, setEditing] = useState(false);

  const recordQuery = useResource(
    () => endpoints.getRecord(tname, recordId),
    [tname, recordId],
  );
  const tableQuery = useResource(() => endpoints.getTableByName(tname), [tname]);
  const historyQuery = useResource(
    () => endpoints.recordHistory(tname, recordId),
    [tname, recordId],
  );

  if (recordQuery.loading || tableQuery.loading) return <Spinner />;
  if (recordQuery.error) return <ErrorBanner error={recordQuery.error} onRetry={recordQuery.refetch} />;
  if (tableQuery.error) return <ErrorBanner error={tableQuery.error} />;

  const record = recordQuery.data;
  const table = tableQuery.data;

  // the first two values name the record: "Ali · Fan motor"
  const name = (table.fields ?? []).slice(0, 2)
    .map((field) => formatCell(record[field.col_name])).filter(Boolean).join(" · ");

  return (
    <>
      <div><Link to={`/lists/${tname}`}>‹ {table.name}</Link></div>
      <div className="page-head">
        <h2 className="grow">{name || `Record ${record.id}`}</h2>
        <Button onClick={() => setEditing(true)}>Edit</Button>
      </div>

      <div className="card detail-card">
        {(table.fields ?? []).map((field) => (
          <div key={field.col_name} className="detail-row">
            <div className="detail-row__label muted">{field.name}</div>
            <div className="detail-row__value">
              {(field.ftype === "image" || field.ftype === "file") && record[field.col_name] ? (
                field.ftype === "image" ? (
                  <img
                    src={record[field.col_name]}
                    alt={field.name}
                    style={{ maxWidth: 200, maxHeight: 160 }}
                  />
                ) : (
                  <a
                    href={record[field.col_name]}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Open file
                  </a>
                )
              ) : (
                showValue(field, record[field.col_name])
              )}
            </div>
          </div>
        ))}
        <div className="muted">Created {formatDateTime(record.created_at)}</div>
      </div>

      {(record.linked ?? []).length > 0 && (
        <div className="card detail-card">
          <h3>Linked records</h3>
          {record.linked.map((link) => (
            <div key={link.tname} className="detail-row">
              <div>
                <Link to={`/lists/${link.tname}`}>{link.list}</Link>
                <span className="muted"> — </span>
                {(link.ids ?? []).map((id, i) => (
                  <span key={id}>
                    {i > 0 && ", "}
                    <Link to={`/lists/${link.tname}/${id}`}>#{id}</Link>
                  </span>
                ))}
              </div>
              <span className="muted">{link.count} linked</span>
            </div>
          ))}
        </div>
      )}

      {(historyQuery.data?.items ?? []).length > 0 && (
        <div className="card detail-card">
          <h3>History</h3>
          {historyQuery.data.items.map((entry) => {
            const changes = [];
            if (entry.changes?.old && entry.changes?.new) {
              for (const [key, newValue] of Object.entries(entry.changes.new)) {
                const oldValue = entry.changes.old[key];
                if (String(oldValue ?? "") !== String(newValue ?? "")) {
                  changes.push(`${key}: ${String(oldValue ?? "—")} → ${String(newValue ?? "—")}`);
                }
              }
            }
            return (
              <div key={entry.id} className="detail-row">
                <div>
                  <span>
                    {DID[entry.action] ?? entry.action} by {entry.by ?? "the system"}, {formatDateTime(entry.when)}
                  </span>
                  {changes.length > 0 && (
                    <div className="muted" style={{ fontSize: "0.85em" }}>
                      {changes.slice(0, 6).join(" · ")}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {editing && (
        <RecordFormDialog
          tname={tname}
          fields={table.fields ?? []}
          recordId={record.id}
          onClose={() => setEditing(false)}
          onSaved={() => {
            setEditing(false);
            recordQuery.refetch();
            historyQuery.refetch();
          }}
        />
      )}
    </>
  );
}
