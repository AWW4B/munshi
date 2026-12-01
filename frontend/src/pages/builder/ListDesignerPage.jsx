import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useToast } from "../../context/ToastContext";
import { useConfirm } from "../../context/ConfirmContext";
import { Spinner, ErrorBanner } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";
import { FieldEditorRow, CORE_RELATION_TARGETS } from "./FieldEditorRow";
import { serializeField } from "./fieldUtils";
import { LOCAL_SHOP, SITE } from "../../lib/site";

const PERM_KEYS = [
  ["view", "View"],
  ["add", "Add records"],
  ["edit", "Edit records"],
  ["delete", "Delete / archive"],
  ["export", "Export CSV"],
];

/** Designer for an existing list: fields, add-field, permissions, archive. */
export default function ListDesignerPage() {
  const { tableId } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const confirm = useConfirm();
  const [part, setPart] = useState("Fields");
  const [newField, setNewField] = useState(null);
  const [perms, setPerms] = useState(null);
  const [savingPerms, setSavingPerms] = useState(false);
  const [publicForm, setPublicForm] = useState(null);
  const [savingForm, setSavingForm] = useState(false);
  const [fieldPerms, setFieldPerms] = useState(null);
  const [savingFieldPerms, setSavingFieldPerms] = useState(false);

  const { data: table, loading, error, refetch } = useResource(
    () => endpoints.getTable(tableId),
    [tableId],
  );
  const { data: registry } = useResource(() => endpoints.listTables(), []);

  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  const fieldTypes = registry?.field_types ?? {};
  const relationTargets = [
    ...CORE_RELATION_TARGETS,
    ...(registry?.tables ?? [])
      .filter((t) => t.id !== table.id)
      .map((t) => ({ value: t.tname, label: t.name })),
  ];

  const currentPerms = perms ?? table.perms ?? {};
  const setPerm = (role, key, value) =>
    setPerms({
      ...currentPerms,
      [role]: { ...(currentPerms[role] ?? {}), [key]: value },
    });

  // ---- public form ----
  const currentForm = publicForm ?? table.public_form ?? {};
  const setFormValue = (key, value) =>
    setPublicForm({ ...currentForm, [key]: value });
  const toggleFormField = (col) => {
    const chosen = new Set(currentForm.fields ?? []);
    if (chosen.has(col)) chosen.delete(col);
    else chosen.add(col);
    setFormValue("fields", Array.from(chosen));
  };
  const savePublicForm = async () => {
    setSavingForm(true);
    try {
      await endpoints.updateTable(table.id, { public_form: currentForm });
      toast.success("Public form saved");
      setPublicForm(null);
      refetch();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setSavingForm(false);
    }
  };

  // ---- per-field permissions ----
  const currentFieldPerms = fieldPerms ?? {};
  const fieldPerm = (field, role, action) =>
    Boolean((field.settings?.perms?.[role] ?? {})[action] ?? true);
  const setFieldPerm = (fieldId, role, action, value) => {
    const next = { ...currentFieldPerms };
    const entry = next[fieldId] ?? { role, action, value };
    next[fieldId] = { role, action, value };
    setFieldPerms(next);
  };
  const saveFieldPerms = async () => {
    setSavingFieldPerms(true);
    try {
      // group the diff by field and send one settings patch each
      for (const [fieldIdStr, entry] of Object.entries(currentFieldPerms)) {
        const field = table.fields.find((f) => f.id === Number(fieldIdStr));
        if (!field) continue;
        const rolePerms = {
          ...(field.settings?.perms ?? {}),
          [entry.role]: {
            ...((field.settings?.perms ?? {})[entry.role] ?? {}),
            [entry.action]: entry.value,
          },
        };
        await endpoints.updateFieldSettings(field.id, {
          settings: { ...(field.settings ?? {}), perms: rolePerms },
        });
      }
      toast.success("Field access saved");
      setFieldPerms(null);
      refetch();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setSavingFieldPerms(false);
    }
  };

  const savePerms = async () => {
    setSavingPerms(true);
    try {
      await endpoints.updateTable(table.id, { perms: currentPerms });
      toast.success("Staff access updated");
      setPerms(null);
      refetch();
    } catch (err) {
      toast.error(err.message);
    } finally {
      setSavingPerms(false);
    }
  };

  const addField = async () => {
    try {
      await endpoints.addTableField(table.id, serializeField(newField));
      toast.success("Field added");
      setNewField(null);
      refetch();
    } catch (err) {
      toast.error(err.message);
    }
  };

  const renameField = async (field) => {
    const name = window.prompt("New display name:", field.name);
    if (!name || name === field.name) return;
    try {
      await endpoints.renameField(field.id, name);
      refetch();
    } catch (err) {
      toast.error(err.message);
    }
  };

  const archiveField = async (field) => {
    if (!(await confirm({
      title: "Archive field?",
      message: `"${field.name}" will be hidden; its data is kept.`,
      confirmLabel: "Archive",
      danger: true,
    }))) return;
    try {
      await endpoints.archiveField(field.id);
      refetch();
    } catch (err) {
      toast.error(err.message);
    }
  };

  const archiveList = async () => {
    if (!(await confirm({
      title: `Archive "${table.name}"?`,
      message: "The list disappears from the sidebar; records are kept in the recycle bin.",
      confirmLabel: "Archive list",
      danger: true,
    }))) return;
    await endpoints.archiveTable(table.id);
    toast.success("List archived");
    navigate("/builder");
  };

  return (
    <>
      <div className="page-head">
        <h2 className="grow">{table.name}</h2>
        <Link className="btn btn--ghost" to={`/lists/${table.tname}`}>Open records</Link>
      </div>
      <div className="segmented" role="group" aria-label="Parts of this list">
        {["Fields", "Access", "Public form"].map((name) => (
          <button key={name} type="button" aria-pressed={part === name} onClick={() => setPart(name)}>{name}</button>
        ))}
      </div>

      {part === "Fields" && (
      <>
      <section>
        <h3>Fields</h3>
        <table className="data-table">
          <thead>
            <tr><th>Name</th><th>Type</th><th>Options</th><th /></tr>
          </thead>
          <tbody>
            {table.fields.map((field) => (
              <tr key={field.id}>
                <td>{field.name}</td>
                <td>{field.ftype}</td>
                <td className="muted">
                  {Object.entries(field.settings ?? {})
                    .map(([key, value]) => `${key}: ${value}`)
                    .join(" · ")}
                </td>
                <td className="table-actions">
                  <Button variant="ghost" size="sm" onClick={() => renameField(field)}>
                    Rename
                  </Button>
                  {field.ftype !== "autonumber" && field.ftype !== "calculated" && (
                    <Button variant="ghost" size="sm" onClick={() => archiveField(field)}>
                      Archive
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section>
        {newField ? (
          <>
            <FieldEditorRow
              field={newField}
              fieldTypes={fieldTypes}
              relationTargets={relationTargets}
              onChange={(patch) => setNewField((f) => ({ ...f, ...patch }))}
              onRemove={() => setNewField(null)}
            />
            <Button className="section-actions" onClick={addField}>Add field</Button>
          </>
        ) : (
          <Button variant="ghost" onClick={() => setNewField(blankField())}>
            + Add field
          </Button>
        )}
      </section>
      <div><Button variant="danger" onClick={archiveList}>Archive list</Button></div>
      </>
      )}

      {part === "Access" && (
      <>
      <section className="card">
        <h3>Staff access</h3>
        <p className="muted">
          The owner always has full access. Unticked actions fall back to each
          role&apos;s default (managers: everything; cashiers: view + add).
        </p>
        <table className="data-table">
          <thead>
            <tr>
              <th>Role</th>
              {PERM_KEYS.map(([, label]) => <th key={label}>{label}</th>)}
            </tr>
          </thead>
          <tbody>
            {["manager", "cashier"].map((role) => (
              <tr key={role}>
                <td className="muted" style={{ textTransform: "capitalize" }}>{role}</td>
                {PERM_KEYS.map(([key]) => (
                  <td key={key}>
                    <input
                      type="checkbox"
                      aria-label={`${role} ${key}`}
                      checked={Boolean(currentPerms?.[role]?.[key])}
                      onChange={(event) => setPerm(role, key, event.target.checked)}
                    />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        <Button
          className="section-actions"
          loading={savingPerms}
          onClick={savePerms}
        >
          Save staff access
        </Button>
      </section>

      <section className="card">
        <h3>Field-level access</h3>
        <p className="muted">
          Untick to hide a field (or block editing it) for a role. The owner
          always has full access.
        </p>
        <table className="data-table">
          <thead>
            <tr>
              <th>Field</th>
              <th>Manager can view</th>
              <th>Manager can edit</th>
              <th>Cashier can view</th>
              <th>Cashier can edit</th>
            </tr>
          </thead>
          <tbody>
            {table.fields.filter((f) => !["autonumber", "calculated"].includes(f.ftype)).map((field) => (
              <tr key={field.id}>
                <td>{field.name}</td>
                {["manager", "cashier"].flatMap((role) =>
                  ["view", "edit"].map((action) => (
                    <td key={`${role}-${action}`}>
                      <input
                        type="checkbox"
                        aria-label={`${field.name} ${role} ${action}`}
                        checked={(() => {
                          const pending = currentFieldPerms[field.id];
                          if (pending && pending.role === role && pending.action === action) {
                            return pending.value;
                          }
                          return fieldPerm(field, role, action);
                        })()}
                        onChange={(event) =>
                          setFieldPerm(field.id, role, action, event.target.checked)}
                      />
                    </td>
                  )),
                )}
              </tr>
            ))}
          </tbody>
        </table>
        <Button
          className="section-actions"
          loading={savingFieldPerms}
          onClick={saveFieldPerms}
          disabled={Object.keys(currentFieldPerms).length === 0}
        >
          Save field access
        </Button>
      </section>

      </>
      )}

      {part === "Public form" && (
      <section className="card">
        <h3>Public form</h3>
        <p className="muted">
          Share a link where anyone can submit a record into this list without
          signing in. Submissions can land in the recycle bin first so you can
          approve them.
        </p>
        <div className="field-editor__flags">
          <label>
            <input
              type="checkbox"
              checked={Boolean(currentForm.enabled)}
              onChange={(event) => setFormValue("enabled", event.target.checked)}
            />{" "}
            Enabled
          </label>
          <label>
            <input
              type="checkbox"
              checked={Boolean(currentForm.require_approval)}
              onChange={(event) => setFormValue("require_approval", event.target.checked)}
            />{" "}
            Require approval
          </label>
        </div>
        <div className="field-group">
          <label>Fields on the form</label>
          {table.fields
            .filter((f) => !["autonumber", "calculated"].includes(f.ftype))
            .map((field) => (
              <label key={field.col_name} style={{ display: "block" }}>
                <input
                  type="checkbox"
                  checked={(currentForm.fields ?? []).includes(field.col_name)}
                  onChange={() => toggleFormField(field.col_name)}
                />{" "}
                {field.name}
              </label>
            ))}
        </div>
        <div className="field-group">
          <label>Thank-you message</label>
          <input
            value={currentForm.success_msg ?? ""}
            onChange={(event) => setFormValue("success_msg", event.target.value)}
          />
        </div>
        {currentForm.enabled && LOCAL_SHOP && (
          <p className="muted" role="status">
            This list is on this computer, so people outside cannot open the form yet.
            Sharing it needs remote access, which is not available in this version.
          </p>
        )}
        {currentForm.enabled && !LOCAL_SHOP && (
          <p>
            Share this link:{" "}
            <code>{`${SITE || window.location.origin}/public/${table.tname}`}</code>
          </p>
        )}
        <Button className="section-actions" loading={savingForm} onClick={savePublicForm}>
          Save public form
        </Button>
      </section>
      )}
    </>
  );
}

function blankField() {
  return {
    name: "",
    ftype: "text",
    required: false,
    unique: false,
    searchable: false,
    choices: "",
    target: "",
  };
}
