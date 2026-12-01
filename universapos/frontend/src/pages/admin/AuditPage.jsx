import { useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource, useDebouncedValue } from "../../hooks/useResource";
import { Spinner, ErrorBanner } from "../../components/ui/Feedback";
import { formatDateTime } from "../../lib/format";

const DID = {
  create: "added", update: "changed", archive: "removed", restore: "brought back", delete: "deleted",
  purge: "deleted for good", retention_purge: "deleted for good, after the waiting time,", add_field: "added a field to",
  adjust: "corrected the stock of", cancel: "cancelled", close: "closed", open: "opened", void: "cancelled",
  return: "took a return for", reverse: "reversed", payment: "recorded a payment for", import: "imported",
  send: "sent", export: "exported", revoke: "removed the access of", override: "allowed over the limit for",
};
// whole sentences where "did + thing" would read badly
const WHOLE = {
  demo_data: "loaded the sample data", package_export: "downloaded the whole shop as one file",
  package_restore: "restored the shop from a file", password_changed: "changed their password",
  password_recovered: "set a new password with the recovery code", recovery_code_new: "made a new recovery code",
  sign_in_failed: "typed a wrong password",
};
const THING = {
  products: "a product", product: "a product", customers: "a customer", customer: "a customer",
  suppliers: "a supplier", supplier: "a supplier", categories: "a category", units: "a unit", sale: "a sale",
  purchase: "a purchase", purchase_order: "a supplier order", expense: "an expense", income: "other income",
  stock: "a product", shift: "a shift", user: "a staff sign-in", business: "the business", bb_table: "a list",
  bb_field: "a list field", cfield: "an extra field", agent: "an agent", phone: "a phone", settings: "the settings",
  backup: "a backup", cash: "the cash drawer",
};

/** One line of the record as a sentence: "owner added a list field". */
export function sentence(entry) {
  const who = entry.username || "Someone";
  if (WHOLE[entry.action]) return `${who} ${WHOLE[entry.action]}`;
  const thing = THING[entry.entity] ?? (String(entry.entity).startsWith("cx_")
    ? `an entry in ${String(entry.entity).slice(3).replace(/_/g, " ")}` : String(entry.entity ?? "").replace(/_/g, " "));
  const did = DID[entry.action] ?? String(entry.action).replace(/_/g, " ");
  return `${who} ${did} ${thing}`.trim();
}

/** Who changed what, and when. The record cannot be edited. */
export default function AuditPage() {
  const [search, setSearch] = useState("");
  const q = useDebouncedValue(search.trim(), 300);
  const { data, loading, error, refetch } = useResource(() => endpoints.listAudit({ page_size: 100, q }), [q]);

  if (loading && !data) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  return (
    <>
      <div>
        <h2>Activity</h2>
        <p className="page-subtitle">The last 100 changes. Nothing here can be edited.</p>
      </div>
      <div className="range">
        <label>Search by person or kind<input type="search" value={search} onChange={(e) => setSearch(e.target.value)} /></label>
      </div>
      {(data?.items ?? []).length === 0 ? <p className="muted">Nothing matches.</p> : (
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>What happened</th><th>When</th></tr></thead>
            <tbody>
              {data.items.map((entry, index) => (
                <tr key={entry.id ?? index}>
                  <td>{sentence(entry)}{entry.entity_id ? <span className="cell-sub">Number {entry.entity_id}</span> : null}</td>
                  <td>{formatDateTime(entry.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
