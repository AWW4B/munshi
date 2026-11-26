import { useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useToast } from "../../context/ToastContext";
import { Modal } from "../../components/ui/Modal";
import { Button } from "../../components/ui/Button";
import { FieldEditorRow, CORE_RELATION_TARGETS } from "./FieldEditorRow";
import { serializeField } from "./fieldUtils";

const COLOR_CHOICES = ["#2563eb", "#16a34a", "#d97706", "#dc2626", "#7c3aed", "#0891b2"];

/** Wizard that creates a list (table) together with its initial fields. */
export function CreateListDialog({ fieldTypes, onClose, onCreated }) {
  const toast = useToast();
  const [name, setName] = useState("");
  const [color, setColor] = useState(COLOR_CHOICES[0]);
  const [fields, setFields] = useState([emptyField()]);
  const [saving, setSaving] = useState(false);
  const [applyingTemplate, setApplyingTemplate] = useState(null);

  // Relation fields can point at existing lists; owner-only screen so the
  // registry is always readable here.
  const { data: registry } = useResource(() => endpoints.listTables(), []);
  const { data: templatesData } = useResource(() => endpoints.listTemplates(), []);
  const relationTargets = [
    ...CORE_RELATION_TARGETS,
    ...(registry?.tables ?? []).map((t) => ({ value: t.tname, label: t.name })),
  ];

  const applyTemplate = async (key) => {
    setApplyingTemplate(key);
    try {
      const result = await endpoints.applyTemplate(key);
      const label = templatesData?.templates?.find((t) => t.key === key)?.label ?? key;
      toast.success(
        result.created.length
          ? `${label}: created ${result.created.join(", ")}` +
            (result.skipped.length ? ` (skipped ${result.skipped.join(", ")})` : "")
          : `${label}: all lists already exist`,
      );
      onCreated(null);   // refresh registry; nothing to navigate to
    } catch (err) {
      toast.error(err.message);
    } finally {
      setApplyingTemplate(null);
    }
  };

  const updateField = (index, patch) =>
    setFields((current) =>
      current.map((field, i) => (i === index ? { ...field, ...patch } : field)),
    );
  const removeField = (index) =>
    setFields((current) => current.filter((_, i) => i !== index));

  const create = async () => {
    setSaving(true);
    try {
      const table = await endpoints.createTable({
        name: name.trim(),
        color,
        fields: fields.map(serializeField),
      });
      onCreated(table);
    } catch (err) {
      toast.error(err.message);
      setSaving(false);
    }
  };

  return (
    <Modal title="Create a list" onClose={onClose} wide>
      {(templatesData?.templates ?? []).length > 0 && (
        <div className="field-group">
          <label>Start from an industry template (optional)</label>
          <div className="field-editor__flags">
            {(templatesData?.templates ?? []).map((tpl) => (
              <Button
                key={tpl.key}
                variant="ghost"
                size="sm"
                loading={applyingTemplate === tpl.key}
                onClick={() => applyTemplate(tpl.key)}
              >
                {tpl.label}
              </Button>
            ))}
          </div>
          <p className="muted">
            Templates add ready-made lists (with relations) on top of the POS —
            lists you already have are kept.
          </p>
        </div>
      )}

      <div className="field-group">
        <label>List name (e.g. Vehicles, Jobs, Members)</label>
        <input
          value={name}
          autoFocus
          onChange={(event) => setName(event.target.value)}
        />
      </div>

      <div className="field-group">
        <label>Colour</label>
        <div className="color-picker">
          {COLOR_CHOICES.map((choice) => (
            <button
              key={choice}
              type="button"
              className={`color-choice${color === choice ? " color-choice--active" : ""}`}
              style={{ background: choice }}
              onClick={() => setColor(choice)}
              aria-label={`Colour ${choice}`}
            />
          ))}
        </div>
      </div>

      <h3>Fields</h3>
      {fields.map((field, index) => (
        <FieldEditorRow
          key={index}
          field={field}
          fieldTypes={fieldTypes}
          relationTargets={relationTargets}
          onChange={(patch) => updateField(index, patch)}
          onRemove={() => removeField(index)}
        />
      ))}
      <Button variant="ghost" size="sm" onClick={() => setFields((f) => [...f, emptyField()])}>
        + Add field
      </Button>

      <div className="modal-actions">
        <Button size="lg" className="full-width" loading={saving} onClick={create}>
          Create list
        </Button>
      </div>
    </Modal>
  );
}

function emptyField() {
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
