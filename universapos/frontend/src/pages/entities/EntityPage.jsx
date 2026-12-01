import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { endpoints } from "../../api/endpoints";
import { useResource, useDebouncedValue } from "../../hooks/useResource";
import { useSettings } from "../../context/SettingsContext";
import { useToast } from "../../context/ToastContext";
import { useConfirm } from "../../context/ConfirmContext";
import { useAuth } from "../../context/AuthContext";
import { Spinner, ErrorBanner, EmptyState } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";
import { Modal } from "../../components/ui/Modal";
import { count, formatCell } from "../../lib/format";
import { stockState } from "../../lib/status";
import { ENTITIES, buildEntityPayload } from "./entityConfig";
import { EntityFormDialog } from "./EntityFormDialog";
import { CustomerLedger } from "./CustomerLedger";
import { SupplierLedger } from "./SupplierLedger";

/** The columns of each list: what a person needs to decide, numbers on the right. */
function columnsFor(entityKey, { money, cashier, categories }) {
  if (entityKey === "products") {
    return [
      { label: "Name", main: true, show: (r) => r.name, sub: (r) => r.barcode },
      { label: "Category", show: (r) => categories[r.category_id] ?? "" },
      !cashier && { label: "Cost", num: true, show: (r) => money(r.cost_price) },
      { label: "Price", num: true, show: (r) => money(r.sale_price) },
      { label: "Stock", num: true, show: (r) => {
        const state = stockState(r);
        return state ? <span className={state.tone === "danger" ? "bad-text" : "warn-text"}>
          {state.label === "Out" ? "Out" : `Low · ${r.stock_qty}`}</span> : r.stock_qty;
      } },
    ].filter(Boolean);
  }
  if (entityKey === "categories") return [{ label: "Name", main: true, show: (r) => r.name }];
  const mine = entityKey === "customers" ? "Owes you" : "You owe";
  return [
    { label: "Name", main: true, show: (r) => r.name },
    { label: "Phone", show: (r) => r.phone },
    !cashier && { label: mine, num: true, show: (r) => (r.balance > 0.004 ? money(r.balance)
      : r.balance < -0.004 ? money(r.balance) : <span className="muted">Nothing</span>) },
  ].filter(Boolean);
}

/** Generic list screen for the fixed core entities (products, people). */
export default function EntityPage({ entityKey }) {
  const config = ENTITIES[entityKey];
  const { money } = useSettings();
  const toast = useToast();
  const confirm = useConfirm();
  const { user } = useAuth();
  const cashier = user?.role === "cashier";
  const owner = user?.role === "owner";

  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [only, setOnly] = useState("");
  const [editing, setEditing] = useState(null); // null | "new" | record id
  const [ledgerFor, setLedgerFor] = useState(null);
  const [categoriesOpen, setCategoriesOpen] = useState(false);
  const debouncedSearch = useDebouncedValue(search, 300);

  useEffect(() => setPage(1), [debouncedSearch, only]);
  useEffect(() => { setSearch(""); setOnly(""); setPage(1); }, [entityKey]);

  const { data, loading, error, refetch } = useResource(
    () => endpoints.listEntity(entityKey, { q: debouncedSearch, page, page_size: 25, only }),
    [entityKey, debouncedSearch, page, only],
  );
  const categoryList = useResource(() => endpoints.listCategories({ page_size: 200 }),
    [entityKey, categoriesOpen], { enabled: entityKey === "products" });
  const categories = Object.fromEntries((categoryList.data?.items ?? []).map((c) => [c.id, c.name]));

  const records = data?.items ?? [];
  const total = data?.total ?? 0;
  const pageSize = data?.page_size ?? 25;
  const summary = data?.summary ?? {};
  const customColumns = Object.keys(records[0]?.custom ?? {});
  const people = entityKey === "customers" || entityKey === "suppliers";
  const columns = columnsFor(entityKey, { money, cashier, categories });
  // customers' bills open for everyone; what the shop owes is for managers and the owner
  const hasLedger = entityKey === "customers" || (entityKey === "suppliers" && !cashier);
  const pay = hasLedger && !cashier && entityKey === "suppliers" ? "Pay"
    : entityKey === "customers" && !cashier ? "Receive payment" : null;
  const open = (record) => (hasLedger ? setLedgerFor(record.id) : setEditing(record.id));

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

  const title = people && summary.owed !== undefined
    ? `${entityKey === "customers" ? "Customers owe you" : "You owe suppliers"} ${money(summary.owed)}`
    : config.title;
  const singular = (config.singular ?? config.title.replace(/s$/, "")).toLowerCase();
  const filter = entityKey === "products" ? ["low", `Low or out (${summary.low ?? 0})`]
    : people && !cashier ? ["owed", entityKey === "customers" ? "Owes money" : "To pay"] : null;

  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h2>{title}</h2>
          <div className="page-head__sub">
            {count(total, singular, singular === "category" ? "categories" : undefined)}
            {summary.stock_cost !== undefined && owner ? ` · stock cost ${money(summary.stock_cost)}` : ""}
          </div>
        </div>
        {entityKey === "products" && !cashier && (
          <Button variant="ghost" onClick={() => setCategoriesOpen(true)}>Categories</Button>
        )}
        {entityKey === "customers" && owner && (
          <Link className="btn btn--ghost" to="/paper-ledger">Import paper register</Link>
        )}
        <Button onClick={() => setEditing("new")}>{config.add}</Button>
      </div>

      <div className="range">
        <input
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="Search…"
          aria-label={`Search ${config.title}`}
        />
        {filter && (
          <div className="chips" role="group" aria-label="Show">
            <button type="button" aria-pressed={!only} onClick={() => setOnly("")}>All</button>
            <button type="button" aria-pressed={only === filter[0]} onClick={() => setOnly(filter[0])}>{filter[1]}</button>
          </div>
        )}
      </div>

      {records.length === 0 ? (
        <EmptyState
          title={search || only ? "Nothing matches" : `No ${config.title.toLowerCase()} yet`}
          hint={search || only ? "Change the search or choose All." : `Press ${config.add} to start.`}
        />
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                {columns.map((column) => (
                  <th key={column.label} className={column.num ? "num" : undefined}>{column.label}</th>
                ))}
                {customColumns.map((column) => <th key={column}>{column}</th>)}
                {pay && <th aria-label="Actions" />}
              </tr>
            </thead>
            <tbody>
              {records.map((record) => (
                <tr key={record.id} className="row-click" onClick={() => open(record)}>
                  {columns.map((column) => (
                    <td key={column.label} className={column.num ? "num" : undefined}>
                      {column.main ? (
                        <>
                          <button type="button" className="row-link">{column.show(record)}</button>
                          {column.sub?.(record) && <span className="cell-sub">{column.sub(record)}</span>}
                        </>
                      ) : column.show(record)}
                    </td>
                  ))}
                  {customColumns.map((column) => <td key={column}>{formatCell(record.custom?.[column])}</td>)}
                  {pay && (
                    <td className="num">
                      {record.balance > 0.004 && <Button variant="ghost" size="sm">{pay}</Button>}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {total > pageSize && (
        <Pagination page={page} total={total} pageSize={pageSize} onPageChange={setPage} />
      )}

      {categoriesOpen && <Categories onClose={() => setCategoriesOpen(false)} />}
      {ledgerFor && entityKey === "suppliers" && (
        <SupplierLedger supplierId={ledgerFor} onClose={() => setLedgerFor(null)} onChanged={refetch}
          onEdit={() => { setEditing(ledgerFor); setLedgerFor(null); }} />
      )}
      {ledgerFor && entityKey === "customers" && (
        <CustomerLedger
          customerId={ledgerFor}
          onClose={() => setLedgerFor(null)}
          onChanged={refetch}
          onEdit={() => { setEditing(ledgerFor); setLedgerFor(null); }}
        />
      )}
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
    </>
  );
}

/** Product groups, kept in a window over Products: one name each, with how many products use it. */
function Categories({ onClose }) {
  const toast = useToast();
  const confirm = useConfirm();
  const list = useResource(() => endpoints.listCategories({ page_size: 200 }), []);
  const products = useResource(() => endpoints.listEntity("products", { page_size: 200 }), []);
  const [editing, setEditing] = useState(null);
  const used = (id) => (products.data?.items ?? []).filter((p) => p.category_id === id).length;
  const complete = (products.data?.total ?? 0) <= 200; // counts are shown only when every product was read

  const archive = async (record) => {
    if (!(await confirm({ title: "Move to recycle bin?", message: `"${record.name}" can be restored later.`,
      confirmLabel: "Archive", danger: true }))) return;
    try {
      await endpoints.archiveEntity("categories", record.id);
      setEditing(null);
      list.refetch();
    } catch (err) {
      toast.error(err.message);
    }
  };

  return (
    <>
      <Modal title="Categories" onClose={onClose}>
        <ul className="attention">
          {(list.data?.items ?? []).map((category) => (
            <li key={category.id}>
              <span>{category.name}
                {complete && <span className="muted"> · {count(used(category.id), "product")}</span>}</span>
              <button type="button" className="link-btn" onClick={() => setEditing(category.id)}>Edit</button>
            </li>
          ))}
        </ul>
        <div className="modal-actions">
          <Button onClick={() => setEditing("new")}>Add category</Button>
        </div>
      </Modal>
      {editing !== null && (
        <EntityFormDialog entityKey="categories" recordId={editing === "new" ? null : editing}
          onClose={() => setEditing(null)} onArchived={archive}
          onSaved={() => { setEditing(null); list.refetch(); }} />
      )}
    </>
  );
}

export function Pagination({ page, total, pageSize, onPageChange }) {
  if (total <= pageSize) return <div className="pagination muted">{count(total, "record")}</div>;
  return (
    <div className="pagination">
      <span className="muted">{count(total, "record")}</span>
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
