import { useConfirm } from "../../context/ConfirmContext";
import { Button } from "../../components/ui/Button";

/** Core entities a relation field can point to (allowlisted on the API too). */
export const CORE_RELATION_TARGETS = [
  { value: "customers", label: "Customers" },
  { value: "products", label: "Products" },
  { value: "suppliers", label: "Suppliers" },
  { value: "sales", label: "Sales (by receipt)" },
  { value: "users", label: "Staff (users)" },
];

/**
 * One editable row in the field designer (used by the create wizard and
 * the list designer's "add field" panel).
 */
export function FieldEditorRow({ field, fieldTypes, relationTargets = [], onChange, onRemove, showRemove = true }) {
  const confirm = useConfirm();
  // The API sends a list of type names; Object.keys on it would offer "0", "1", ...
  const typeKeys = Array.isArray(fieldTypes) ? fieldTypes : ["text"];
  const knownTarget = CORE_RELATION_TARGETS.some((t) => t.value === field.target)
    || relationTargets.some((t) => t.value === field.target);

  return (
    <div className="field-editor card">
      <div className="row">
        <input
          className="grow"
          placeholder="Field name"
          value={field.name}
          onChange={(event) => onChange({ name: event.target.value })}
        />
        <select
          value={field.ftype}
          onChange={(event) => onChange({ ftype: event.target.value })}
        >
          {typeKeys.map((type) => (
            <option key={type} value={type}>{type}</option>
          ))}
        </select>
      </div>

      <div className="field-editor__flags">
        <label>
          <input
            type="checkbox"
            checked={field.required}
            onChange={(event) => onChange({ required: event.target.checked })}
          />{" "}
          Required
        </label>
        <label>
          <input
            type="checkbox"
            checked={field.unique}
            onChange={(event) => onChange({ unique: event.target.checked })}
          />{" "}
          Unique
        </label>
        <label>
          <input
            type="checkbox"
            checked={field.searchable}
            onChange={(event) => onChange({ searchable: event.target.checked })}
          />{" "}
          Searchable
        </label>
      </div>

      {field.ftype === "dropdown" && (
        <div className="field-group">
          <label>Options (one per line)</label>
          <textarea
            rows={2}
            value={field.choices}
            onChange={(event) => onChange({ choices: event.target.value })}
          />
        </div>
      )}

      {(field.ftype === "relation" || field.ftype === "relation_multi") && (
        <div className="field-group">
          <label>Points to{field.ftype === "relation_multi" ? " (choose many)" : ""}</label>
          <select
            value={knownTarget ? field.target : ""}
            onChange={(event) => onChange({ target: event.target.value })}
          >
            <option value="" disabled>Choose a list or record type…</option>
            <optgroup label="Core records">
              {CORE_RELATION_TARGETS.map((t) => (
                <option key={t.value} value={t.value}>{t.label}</option>
              ))}
            </optgroup>
            {relationTargets.length > 0 && (
              <optgroup label="Your lists">
                {relationTargets.map((t) => (
                  <option key={t.value} value={t.value}>{t.label}</option>
                ))}
              </optgroup>
            )}
          </select>
          {!knownTarget && field.target && (
            <input
              placeholder="cx_table_name"
              value={field.target}
              onChange={(event) => onChange({ target: event.target.value })}
            />
          )}
        </div>
      )}

      {field.ftype === "dropdown" && (
        <div className="field-group">
          <label>Status workflow (optional) — one rule per line:{" "}
            <code>From &gt; To 1, To 2</code>
          </label>
          <textarea
            rows={2}
            placeholder={"Open > In Progress, Cancelled\nIn Progress > Done, Cancelled"}
            value={field.workflow || ""}
            onChange={(event) => onChange({ workflow: event.target.value })}
          />
          <label>Roles allowed to change this status</label>
          <div className="field-editor__flags">
            {["owner", "manager", "cashier"].map((role) => (
              <label key={role}>
                <input
                  type="checkbox"
                  checked={(field.workflowRoles ?? []).includes(role)}
                  onChange={(event) => {
                    const roles = new Set(field.workflowRoles ?? []);
                    if (event.target.checked) roles.add(role);
                    else roles.delete(role);
                    onChange({ workflowRoles: Array.from(roles) });
                  }}
                />{" "}
                {role}
              </label>
            ))}
          </div>
        </div>
      )}

      {showRemove && (
        <div className="field-editor__actions">
          <Button
            variant="ghost"
            size="sm"
            onClick={async () => {
              if (field.name && !(await confirm({
                title: "Remove field?",
                message: `"${field.name}" will not be created.`,
                confirmLabel: "Remove",
                danger: true,
              }))) return;
              onRemove();
            }}
          >
            Remove field
          </Button>
        </div>
      )}
    </div>
  );
}
