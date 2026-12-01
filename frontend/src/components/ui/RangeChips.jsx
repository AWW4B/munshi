import { daysAgo } from "../../lib/format";
import { DateInput } from "./DateInput";

const RANGES = {
  today: ["Today", () => [daysAgo(0), daysAgo(0)]],
  yesterday: ["Yesterday", () => [daysAgo(1), daysAgo(1)]],
  week: ["7 days", () => [daysAgo(6), daysAgo(0)]],
  days30: ["30 days", () => [daysAgo(29), daysAgo(0)]],
  month: ["Month", () => [`${daysAgo(0).slice(0, 8)}01`, daysAgo(0)]],
  all: ["All", () => ["", ""]],
  custom: ["Custom", null],
};

/** The dates a chip stands for. */
export const rangeDates = (key) => RANGES[key][1]();

/** One click for the usual periods; Custom opens two day-first date boxes. */
export function RangeChips({ options, value, from, to, onChange }) {
  return (
    <div className="range">
      <div className="chips" role="group" aria-label="Period">
        {options.map((key) => (
          <button key={key} type="button" aria-pressed={value === key}
            onClick={() => (key === "custom" ? onChange(key, from, to) : onChange(key, ...rangeDates(key)))}>
            {RANGES[key][0]}
          </button>
        ))}
      </div>
      {value === "custom" && (
        <>
          <label>From<DateInput value={from} onChange={(e) => onChange("custom", e.target.value, to)} /></label>
          <label>To<DateInput value={to} onChange={(e) => onChange("custom", from, e.target.value)} /></label>
        </>
      )}
    </div>
  );
}
