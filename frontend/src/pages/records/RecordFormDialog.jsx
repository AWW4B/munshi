import { useEffect, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useToast } from "../../context/ToastContext";
import { useConfirm } from "../../context/ConfirmContext";
import { Modal } from "../../components/ui/Modal";
import { Button } from "../../components/ui/Button";
import { FieldGroup } from "../../components/fields/FieldInput";
import { Spinner } from "../../components/ui/Feedback";

const COMPUTED_TYPES = ["autonumber", "calculated"];

/** Core relation targets and the field their dropdown labels come from. */
const CORE_LABEL_FIELD = {
  products: "name", customers: "name", suppliers: "name",
  sales: "receipt_no", users: "username",
};

/**
 * Create/edit dialog for a record on a Business Builder table.
 * The form is generated from the table's field metadata; relation fields
 * load their target's records as dropdown options (custom lists and core
 * entities alike), and image/file fields upload through /api/uploads.
 */
export function RecordFormDialog({ tname, fields, recordId, onClose, onSaved }) {
  const toast = useToast();
  const confirm = useConfirm();

  const [record, setRecord] = useState(null);
  const [values, setValues] = useState({});
  const [relationOptions, setRelationOptions] = useState({});
  const [uploading, setUploading] = useState(false);
  const [saving, setSaving] = useState(false);

  const editableFields = fields.filter((field) => !COMPUTED_TYPES.includes(field.ftype));

  useEffect(() => {
    let cancelled = false;
    async function load() {
      const relationFields = fields.filter(
        (f) => (f.ftype === "relation" || f.ftype === "relation_multi") && f.settings?.target);
      const options = {};
      await Promise.all(relationFields.map(async (field) => {
        const target = field.settings.target;
        try {
          if (target.startsWith("cx_")) {
            const [meta, result] = await Promise.all([
              endpoints.getTableByName(target),
              endpoints.listRecords(target, { page_size: 200 }),
            ]);
            const labelField = meta.display_field;
            options[field.col_name] = result.items.map((item) => ({
              id: item.id,
              label: (labelField && item[labelField]) || `#${item.id}`,
            }));
          } else if (CORE_LABEL_FIELD[target]) {
            const fetcher = target === "sales"
              ? endpoints.listSales({ page_size: 200 })
              : target === "users"
                ? endpoints.listUsers()
                : endpoints.listEntity(target, { page_size: 200 });
            const result = await fetcher;
            options[field.col_name] = result.items.map((item) => ({
              id: item.id,
              label: item[CORE_LABEL_FIELD[target]] || `#${item.id}`,
            }));
          } else {
            options[field.col_name] = [];
          }
        } catch {
          options[field.col_name] = [];
        }
      }));
      if (cancelled) return;
      setRelationOptions(options);
      if (recordId) {
        const existing = await endpoints.getRecord(tname, recordId);
        if (cancelled) return;
        setRecord(existing);
        setValues(Object.fromEntries(
          editableFields.map((field) => [field.col_name, existing[field.col_name] ?? ""]),
        ));
      } else {
        setRecord({});
      }
    }
    load().catch((err) => toast.error(err.message));
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tname, recordId]);

  if (record === null) return <Spinner />;

  const setValue = (colName, value) =>
    setValues((current) => ({ ...current, [colName]: value }));

  const handleSave = async () => {
    setSaving(true);
    try {
      const payload = { ...values };
      if (record.updated_at) payload._expected_updated_at = record.updated_at;
      if (recordId) await endpoints.updateRecord(tname, recordId, payload);
      else await endpoints.createRecord(tname, payload);
      onSaved();
    } catch (err) {
      toast.error(err.message);
      setSaving(false);
    }
  };

  const handleArchive = async () => {
    if (!(await confirm({
      title: "Move to recycle bin?",
      message: "This record will be hidden but can be restored later.",
      confirmLabel: "Archive",
      danger: true,
    }))) return;
    try {
      await endpoints.archiveRecord(tname, recordId);
      onSaved();
    } catch (err) {
      toast.error(err.message);
    }
  };

  const renderField = (field) => {
    const value = values[field.col_name] ?? "";
    const { settings = {} } = field;

    if (field.ftype === "relation") {
      const options = relationOptions[field.col_name] ?? [];
      return (
        <select
          value={value}
          required={Boolean(settings.required)}
          onChange={(event) => setValue(field.col_name, event.target.value)}
        >
          <option value="" />
          {options.map((option) => (
            <option key={option.id} value={option.id}>{option.label}</option>
          ))}
        </select>
      );
    }

    if (field.ftype === "relation_multi") {
      const options = relationOptions[field.col_name] ?? [];
      const selected = Array.isArray(value) ? value.map(String) : [];
      return (
        <select
          multiple
          value={selected}
          onChange={(event) =>
            setValue(field.col_name,
              Array.from(event.target.selectedOptions, (o) => Number(o.value)))
          }
        >
          {options.map((option) => (
            <option key={option.id} value={option.id}>{option.label}</option>
          ))}
        </select>
      );
    }

    if (field.ftype === "image" || field.ftype === "file") {
      return (
        <div className="upload-widget">
          {value ? (
            <div className="upload-widget__preview">
              {field.ftype === "image" ? (
                <img
                  src={value}
                  alt={field.name}
                  style={{ maxWidth: 160, maxHeight: 120, display: "block" }}
                />
              ) : (
                <a
                  href={value}
                  target="_blank"
                  rel="noreferrer"
                >
                  Open file
                </a>
              )}
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setValue(field.col_name, "")}
              >
                Remove
              </Button>
            </div>
          ) : (
            <input
              type="file"
              accept={field.ftype === "image"
                ? "image/png,image/jpeg,image/gif,image/webp"
                : "image/png,image/jpeg,image/gif,image/webp,application/pdf"}
              disabled={uploading}
              onChange={async (event) => {
                const file = event.target.files?.[0];
                if (!file) return;
                setUploading(true);
                try {
                  const result = await endpoints.uploadFile(file);
                  setValue(field.col_name, result.url);
                } catch (err) {
                  toast.error(err.message);
                } finally {
                  setUploading(false);
                }
              }}
            />
          )}
          {uploading && <span className="muted">Uploading…</span>}
        </div>
      );
    }

    if (field.ftype === "dropdown") {
      return (
        <select
          value={value}
          required={Boolean(settings.required)}
          onChange={(event) => setValue(field.col_name, event.target.value)}
        >
          <option value="" />
          {(settings.choices ?? []).map((choice) => (
            <option key={choice} value={choice}>{choice}</option>
          ))}
        </select>
      );
    }

    if (field.ftype === "multiselect") {
      const selected = Array.isArray(value) ? value : [];
      return (
        <select
          multiple
          value={selected}
          onChange={(event) =>
            setValue(field.col_name, Array.from(event.target.selectedOptions, (o) => o.value))
          }
        >
          {(settings.choices ?? []).map((choice) => (
            <option key={choice} value={choice}>{choice}</option>
          ))}
        </select>
      );
    }

    if (field.ftype === "yesno") {
      return (
        <select
          value={value ? "1" : "0"}
          onChange={(event) => setValue(field.col_name, event.target.value)}
        >
          <option value="0">No</option>
          <option value="1">Yes</option>
        </select>
      );
    }

    const inputType = {
      number: "number", decimal: "number", currency: "number",
      percentage: "number", date: "date", time: "time",
      datetime: "datetime-local", email: "email", url: "url",
    }[field.ftype] ?? "text";

    return (
      <input
        type={inputType}
        value={value}
        required={Boolean(settings.required)}
        onChange={(event) => setValue(field.col_name, event.target.value)}
      />
    );
  };

  return (
    <Modal title={`${recordId ? "Edit" : "New"} record`} onClose={onClose} wide>
      {editableFields.map((field) => (
        <FieldGroup key={field.col_name} label={field.name}>
          {renderField(field)}
        </FieldGroup>
      ))}
      <div className="modal-actions">
        {recordId && <Button variant="ghost" onClick={handleArchive}>Archive</Button>}
        <Button loading={saving} onClick={handleSave}>Save</Button>
      </div>
    </Modal>
  );
}
