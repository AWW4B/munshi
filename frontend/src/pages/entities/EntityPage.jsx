import { useEffect, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource, useDebouncedValue } from "../../hooks/useResource";
import { useSettings } from "../../context/SettingsContext";
import { useToast } from "../../context/ToastContext";
import { useConfirm } from "../../context/ConfirmContext";
import { useAuth } from "../../context/AuthContext";
import { Spinner, ErrorBanner, EmptyState } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";
import { formatCell } from "../../lib/format";
import { ENTITIES, buildEntityPayload } from "./entityConfig";
import { EntityFormDialog } from "./EntityFormDialog";
import { CustomerLedger } from "./CustomerLedger";
import { SupplierLedger } from "./SupplierLedger";

/** Generic list screen for the fixed core entities (products, people). */
export default function EntityPage({ entityKey }) {
  const config = ENTITIES[entityKey];
  const { money } = useSettings();
  const toast = useToast();
  const confirm = useConfirm();
  const { user } = useAuth();

  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState(null); // null | "new" | record id
  const debouncedSearch = useDebouncedValue(search, 300);

  useEffect(() => setPage(1), [debouncedSearch]);

  const { data, loading, error, refetch } = useResource(
    () => endpoints.listEntity(entityKey, {
      q: debouncedSearch,
      page,
      page_size: 25,
    }),
    [entityKey, debouncedSearch, page],
  );

  const records = data?.items ?? [];
  const total = data?.total ?? 0;
  const pageSize = data?.page_size ?? 25;
  const customColumns = Object.keys(records[0]?.custom ?? {});

  const [ledgerFor, setLedgerFor] = useState(null);

  const handleArchive = async (record) => {
    const label = record.name ?? `#${record.id}`;
    if (!(await confirm({
      title: "Move to recycle bin?",
      message: `"${label}" will be hidden but can be restored later.`,
      confirmLabel: "Archive",
      danger: true,
    }))) return;
    try {
      await endpoints.archiveEntity(entityKey, record.id);
      toast.success("Archived");
      setEditing(null);
      refetch();
    } catch (err) {
      toast.error(err.message);
    }
  };

  if (loading && !data) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  return (
    <>
      <div className="page-head">
        <h2 className="grow">{config.title}</h2>
        <input
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="Search…"
          aria-label={`Search ${config.title}`}
        />
        <Button onClick={() => setEditing("new")}>+ Add</Button>
      </div>

      {records.length === 0 ? (
        <EmptyState
          title="No records yet"
          hint={`Add your first ${(config.singular ?? config.title.replace(/s$/, "")).toLowerCase()} to get started.`}
        />
      ) : (
        <table className="data-table">
          <thead>
            <tr>
              {config.columns.map((column) => (
                <th key={column.key}>{column.label}</th>
              ))}
              {customColumns.map((column) => (
                <th key={column}>{column}</th>
              ))}
              <th aria-label="Actions" />
            </tr>
          </thead>
          <tbody>
            {records.map((record) => (
              <tr key={record.id} className="row-click" onClick={() => setEditing(record.id)}>
                {config.columns.map((column) => (
                  <td key={column.key}>
                    {column.kind === "money" ? money(record[column.key]) : formatCell(record[column.key])}
                  </td>
                ))}
                {customColumns.map((column) => (
                  <td key={column}>{formatCell(record.custom?.[column])}</td>
                ))}
                <td onClick={(event) => event.stopPropagation()}>
                  {(entityKey === "customers" || (entityKey === "suppliers" && user?.role !== "cashier")) && (
                    <Button variant="ghost" size="sm" onClick={() => setLedgerFor(record.id)}>Ledger</Button>
                  )}
                  <Button variant="ghost" size="sm" onClick={() => setEditing(record.id)}>
                    Edit
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <Pagination
        page={page}
        total={total}
        pageSize={pageSize}
        onPageChange={setPage}
      />

      {editing !== null && (
        <EntityFormDialog
          entityKey={entityKey}
          recordId={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onArchived={handleArchive}
          onSaved={() => {
            setEditing(null);
            toast.success("Saved");
            refetch();
          }}
        />
      )}
      {ledgerFor && entityKey === "suppliers" && (
        <SupplierLedger supplierId={ledgerFor} onClose={() => setLedgerFor(null)} onChanged={refetch} />
      )}
      {ledgerFor && entityKey === "customers" && (
        <CustomerLedger
          customerId={ledgerFor}
          onClose={() => setLedgerFor(null)}
          onChanged={refetch}
        />
      )}
    </>
  );
}

export function Pagination({ page, total, pageSize, onPageChange }) {
  if (total <= pageSize) return <div className="pagination muted">{total} records</div>;
  return (
    <div className="pagination">
      <span className="muted">{total} records</span>
      <div className="grow" />
      <Button variant="ghost" size="sm" disabled={page <= 1} onClick={() => onPageChange(page - 1)}>
        ‹ Prev
      </Button>
      <span className="muted">Page {page}</span>
      <Button
        variant="ghost"
        size="sm"
        disabled={page * pageSize >= total}
        onClick={() => onPageChange(page + 1)}
      >
        Next ›
      </Button>
    </div>
  );
}
