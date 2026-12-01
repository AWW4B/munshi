import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { endpoints } from "../../api/endpoints";
import { useResource, useDebouncedValue } from "../../hooks/useResource";
import { useAuth } from "../../context/AuthContext";
import { Spinner, ErrorBanner, EmptyState } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";
import { RowMenu } from "../../components/ui/RowMenu";
import { showValue } from "./show";
import { Pagination } from "../entities/EntityPage";
import { RecordFormDialog } from "./RecordFormDialog";
import { ImportDialog } from "./ImportDialog";

/**
 * Auto-generated list screen for a Business Builder table.
 * Columns and forms are derived entirely from the table's field metadata.
 */
export default function RecordListPage() {
  const { tname } = useParams();
  const navigate = useNavigate();
  const { isOwner } = useAuth();
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState(null); // null | "new" | record id
  const [importing, setImporting] = useState(false);
  const debouncedSearch = useDebouncedValue(search, 300);

  useEffect(() => setPage(1), [tname, debouncedSearch]);

  const { data: table, loading: metaLoading, error: metaError } = useResource(
    () => endpoints.getTableByName(tname),
    [tname],
  );
  const { data, loading, error, refetch } = useResource(
    () => endpoints.listRecords(tname, { q: debouncedSearch, page, page_size: 25 }),
    [tname, debouncedSearch, page],
  );

  if (metaLoading || (loading && !data)) return <Spinner />;
  if (metaError) return <ErrorBanner error={metaError} />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  const fields = table.fields ?? [];
  const visibleFields = fields.slice(0, 6);
  const records = data?.items ?? [];

  return (
    <>
      <div className="page-head">
        <h2 className="grow">{table.name}</h2>
        <RowMenu text="More">
          {isOwner && <Link to={`/builder/${table.id}`}>Design</Link>}
          <a href={endpoints.exportXlsxUrl(tname)}>Excel</a>
          <a href={endpoints.exportCsvUrl(tname)}>CSV</a>
          <button type="button" onClick={() => setImporting(true)}>Import</button>
        </RowMenu>
        <Button onClick={() => setEditing("new")}>Add</Button>
      </div>
      <div className="range">
        <input
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="Search…"
          aria-label={`Search ${table.name}`}
        />
      </div>

      {records.length === 0 ? (
        <EmptyState title="No records yet." hint={`Press Add for the first one in ${table.name}.`} />
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>{visibleFields.map((field) => <th key={field.col_name}>{field.name}</th>)}</tr>
            </thead>
            <tbody>
              {records.map((record) => (
                <tr key={record.id} className="row-click" onClick={() => navigate(`/lists/${tname}/${record.id}`)}>
                  {visibleFields.map((field, index) => (
                    <td key={field.col_name}>
                      {index === 0 ? (
                        <button type="button" className="row-link">
                          {showValue(field, record[field.col_name]) || `Record ${record.id}`}
                        </button>
                      ) : showValue(field, record[field.col_name])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Pagination
        page={page}
        total={data?.total ?? 0}
        pageSize={data?.page_size ?? 25}
        onPageChange={setPage}
      />

      {editing !== null && (
        <RecordFormDialog
          tname={tname}
          fields={fields}
          recordId={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            refetch();
          }}
        />
      )}

      {importing && (
        <ImportDialog
          tname={tname}
          fields={fields}
          onClose={() => setImporting(false)}
          onImported={() => {
            setImporting(false);
            refetch();
          }}
        />
      )}
    </>
  );
}
