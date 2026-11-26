import { useEffect, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useToast } from "../../context/ToastContext";
import { useConfirm } from "../../context/ConfirmContext";
import { Modal } from "../../components/ui/Modal";
import { Button } from "../../components/ui/Button";
import { FieldGroup, FieldInput } from "../../components/fields/FieldInput";
import { Spinner } from "../../components/ui/Feedback";
import { ENTITIES, buildEntityPayload } from "./entityConfig";

/**
 * Create/edit dialog for a core entity, including its custom fields.
 * Reference fields (category, unit) load their options on open.
 */
export function EntityFormDialog({ entityKey, recordId, onClose, onSaved, onArchived }) {
  const config = ENTITIES[entityKey];
  const toast = useToast();
  const confirm = useConfirm();

  const [record, setRecord] = useState(null);
  const [customFields, setCustomFields] = useState([]);
  const [refOptions, setRefOptions] = useState({ categories: [], units: [] });
  const [formState, setFormState] = useState({});
  const [customValues, setCustomValues] = useState({});
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      const [customFieldsData, categories, units] = await Promise.all([
        endpoints.listCoreFields(entityKey),
        endpoints.listCategories({ page_size: 200 }),
        endpoints.listUnits({ page_size: 200 }),
      ]);
      if (cancelled) return;
      setCustomFields(customFieldsData.fields ?? []);
      setRefOptions({ categories: categories.items, units: units.items });
      if (recordId) {
        const existing = await endpoints.getEntity(entityKey, recordId);
        if (cancelled) return;
        setRecord(existing);
        setFormState(Object.fromEntries(
          config.formFields.map((field) => [field.key, existing[field.key] ?? ""]),
        ));
        setCustomValues(existing.custom ?? {});
      } else {
        setRecord({});
      }
    }
    load().catch((err) => toast.error(err.message));
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [entityKey, recordId]);

  if (record === null) return <Spinner />;

  const setValue = (key, value) =>
    setFormState((current) => ({ ...current, [key]: value }));
  const setCustomValue = (name, value) =>
    setCustomValues((current) => ({ ...current, [name]: value }));

  const handleSave = async () => {
    setSaving(true);
    try {
      const payload = buildEntityPayload(entityKey, formState, customValues, Boolean(recordId));
      if (recordId) await endpoints.updateEntity(entityKey, recordId, payload);
      else await endpoints.createEntity(entityKey, payload);
      onSaved();
    } catch (err) {
      toast.error(err.message);
      setSaving(false);
    }
  };

  const handleArchive = async () => {
    if (await confirm({
      title: "Move to recycle bin?",
      message: "This record will be hidden but can be restored later.",
      confirmLabel: "Archive",
      danger: true,
    })) {
      onArchived(record);
    }
  };

  const renderFormField = (field) => {
    const value = formState[field.key] ?? "";
    const disabled = field.createOnly && recordId;
    if (field.type === "ref") {
      const options = refOptions[field.ref] ?? [];
      return (
        <select
          value={value}
          disabled={disabled}
          onChange={(event) => setValue(field.key, event.target.value)}
        >
          <option value="" />
          {options.map((option) => (
            <option key={option.id} value={option.id}>{option.name}</option>
          ))}
        </select>
      );
    }
    if (field.type === "textarea") {
      return (
        <textarea
          rows={2}
          value={value}
          disabled={disabled}
          onChange={(event) => setValue(field.key, event.target.value)}
        />
      );
    }
    return (
      <input
        type={field.type === "number" ? "number" : "text"}
        value={value}
        disabled={disabled}
        onChange={(event) => setValue(field.key, event.target.value)}
      />
    );
  };

  return (
    <Modal
      title={`${recordId ? "Edit" : "Add"} ${config.title.replace(/s$/, "")}`}
      onClose={onClose}
      wide
    >
      {config.formFields.map((field) => (
        <FieldGroup key={field.key} label={field.label}>
          {renderFormField(field)}
        </FieldGroup>
      ))}

      {customFields.length > 0 && <h3>Custom fields</h3>}
      {customFields.map((field) => (
        <FieldGroup key={field.name} label={field.name}>
          <FieldInput
            field={field}
            value={customValues[field.name]}
            onChange={setCustomValue}
          />
        </FieldGroup>
      ))}

      <div className="modal-actions">
        {recordId && (
          <Button variant="ghost" onClick={handleArchive}>Archive</Button>
        )}
        <Button onClick={handleSave} loading={saving}>Save</Button>
      </div>
    </Modal>
  );
}
