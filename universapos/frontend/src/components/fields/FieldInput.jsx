/**
 * Controlled input for a custom-field / builder-field definition.
 *
 * A field definition looks like:
 *   { name, ftype, settings: { required, choices, default, … } }
 *
 * The parent owns the value: `onChange(name, value)`.
 * Multi-select fields report an array; everything else a string.
 */

const INPUT_TYPE_BY_FTYPE = {
  number: "number",
  decimal: "number",
  currency: "number",
  percentage: "number",
  date: "date",
  time: "time",
  datetime: "datetime-local",
  email: "email",
  url: "url",
};

export function FieldInput({ field, value, onChange }) {
  const { name, ftype, settings = {} } = field;
  const effective = value ?? settings.default ?? "";
  const common = {
    id: `field-${name}`,
    required: Boolean(settings.required),
    onChange: (event) => onChange(name, event.target.value),
  };

  if (ftype === "dropdown" && settings.choices) {
    return (
      <select
        {...common}
        value={effective}
      >
        <option value="" />
        {settings.choices.map((choice) => (
          <option key={choice} value={choice}>{choice}</option>
        ))}
      </select>
    );
  }

  if (ftype === "multiselect" && settings.choices) {
    const selected = Array.isArray(effective) ? effective : [];
    return (
      <select
        {...common}
        multiple
        value={selected}
        onChange={(event) =>
          onChange(name, Array.from(event.target.selectedOptions, (o) => o.value))
        }
      >
        {settings.choices.map((choice) => (
          <option key={choice} value={choice}>{choice}</option>
        ))}
      </select>
    );
  }

  if (ftype === "yesno") {
    return (
      <select {...common} value={effective ? "1" : "0"}>
        <option value="0">No</option>
        <option value="1">Yes</option>
      </select>
    );
  }

  return (
    <input
      {...common}
      type={INPUT_TYPE_BY_FTYPE[ftype] ?? "text"}
      value={effective}
    />
  );
}

/** Labelled wrapper used by every generated form. */
export function FieldGroup({ label, children }) {
  return (
    <div className="field-group">
      <label>{label}</label>
      {children}
    </div>
  );
}
