import { useEffect, useRef, useState } from "react";
import { formatDay, parseDay } from "../../lib/format";

/**
 * A date box that always reads day first, whatever the computer's own setting: type "1/12/2026"
 * or pick from the calendar. `onChange` receives { target: { value: "YYYY-MM-DD" | "" } }.
 */
export function DateInput({ value, onChange, ...rest }) {
  const picker = useRef(null);
  const shown = value ? formatDay(value) : "";
  const [text, setText] = useState(shown);
  useEffect(() => setText(shown), [shown]);
  const commit = () => {
    const day = text.trim() ? parseDay(text) : "";
    if (text.trim() && !day) setText(shown); // not a date: keep what was there
    else if (day !== String(value || "").slice(0, 10)) onChange({ target: { value: day } });
    else setText(shown);
  };
  return (
    <span className="date-input">
      <input {...rest} type="text" value={text} placeholder="Day Month Year" autoComplete="off"
        onChange={(event) => setText(event.target.value)} onBlur={commit}
        onKeyDown={(event) => event.key === "Enter" && commit()} />
      <button type="button" aria-label="Open calendar" disabled={rest.disabled}
        onClick={() => picker.current?.showPicker?.()}>▾</button>
      <input ref={picker} type="date" tabIndex={-1} aria-hidden="true" className="date-input__picker"
        value={String(value || "").slice(0, 10)} onChange={(event) => onChange(event)} />
    </span>
  );
}
