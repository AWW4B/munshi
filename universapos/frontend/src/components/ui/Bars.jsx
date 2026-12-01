/** Horizontal bars, largest first as given: items are { name, value, text, note }. */
export function Bars({ items, label }) {
  const max = Math.max(...items.map((item) => Math.abs(item.value)), 1);
  return (
    <ul className="bars" aria-label={label}>
      {items.map((item) => (
        <li key={item.name}>
          <span>{item.name}</span>
          <span aria-hidden="true"><span className="bar" style={{ display: "block", width: `${(Math.abs(item.value) / max) * 100}%` }} /></span>
          <span className="bars__value">{item.text}{item.note && <span className="muted"> · {item.note}</span>}</span>
        </li>
      ))}
    </ul>
  );
}
