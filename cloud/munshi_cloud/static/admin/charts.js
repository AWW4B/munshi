// Small, dependency-free SVG charts. Colours and strokes come from CSS classes (console.css), so light and dark themes work and the CSP
// (no inline styles) is respected. Every chart has a text alternative and every mark carries a native tooltip (<title>).
const NS = "http://www.w3.org/2000/svg";

function el(tag, attrs = {}, ...kids) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v != null) node.setAttribute(k, v);
  for (const kid of kids) node.append(kid);
  return node;
}
const title = (text) => { const t = document.createElementNS(NS, "title"); t.textContent = text; return t; };

const nice = (max) => {
  if (max <= 0) return 1;
  const pow = 10 ** Math.floor(Math.log10(max));
  for (const step of [1, 2, 2.5, 5, 10]) if (step * pow >= max) return step * pow;
  return 10 * pow;
};

/** Compact numbers for axes: 1.2k, 3.4M. */
export const compact = (n) => (n == null ? "-" : Math.abs(n) >= 1e6 ? `${+(n / 1e6).toFixed(1)}M` : Math.abs(n) >= 1e3 ? `${+(n / 1e3).toFixed(1)}k` : `${+n.toFixed(2)}`);

function frame(width, height, label) {
  return el("svg", { viewBox: `0 0 ${width} ${height}`, class: "chart", role: "img", "aria-label": label, preserveAspectRatio: "xMidYMid meet" });
}

/**
 * Line chart. series: [{ name, points: [{ x: epochSeconds, y: number|null }], tone }]. Gaps (null) break the line.
 * format(y) shapes the tooltip and the axis labels; xFormat(x) shapes the x labels.
 */
export function lineChart({ series, label, format = compact, xFormat = (x) => new Date(x * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" }), height = 200 }) {
  const W = 720, H = height, m = { l: 48, r: 12, t: 12, b: 24 };
  const all = series.flatMap((s) => s.points.filter((p) => p.y != null));
  const svg = frame(W, H, label);
  if (!all.length) { svg.append(el("text", { x: W / 2, y: H / 2, class: "chart-empty", "text-anchor": "middle" }, document.createTextNode("No data in this range"))); return svg; }
  const xs = all.map((p) => p.x), x0 = Math.min(...xs), x1 = Math.max(...xs);
  const y1 = nice(Math.max(...all.map((p) => p.y)));
  const X = (x) => m.l + (x1 === x0 ? (W - m.l - m.r) / 2 : ((x - x0) / (x1 - x0)) * (W - m.l - m.r));
  const Y = (y) => H - m.b - (y / y1) * (H - m.t - m.b);
  for (let i = 0; i <= 4; i++) {
    const v = (y1 / 4) * i, y = Y(v);
    svg.append(el("line", { x1: m.l, x2: W - m.r, y1: y, y2: y, class: "chart-grid" }), el("text", { x: m.l - 6, y: y + 4, class: "chart-axis", "text-anchor": "end" }, document.createTextNode(format(v))));
  }
  const ticks = Math.min(6, xs.length);
  for (let i = 0; i < ticks; i++) {
    const x = x0 + ((x1 - x0) * i) / Math.max(1, ticks - 1);
    svg.append(el("text", { x: X(x), y: H - 6, class: "chart-axis", "text-anchor": i === 0 ? "start" : i === ticks - 1 ? "end" : "middle" }, document.createTextNode(xFormat(x))));
  }
  series.forEach((s, i) => {
    const tone = s.tone ?? `s${i}`;
    let d = "", pen = false;
    for (const p of s.points) { if (p.y == null) { pen = false; continue; } d += `${pen ? "L" : "M"}${X(p.x).toFixed(1)},${Y(p.y).toFixed(1)}`; pen = true; }
    svg.append(el("path", { d, class: `chart-line chart-${tone}`, fill: "none" }));
    for (const p of s.points) if (p.y != null) svg.append(el("circle", { cx: X(p.x), cy: Y(p.y), r: s.points.length > 60 ? 1.5 : 3, class: `chart-dot chart-${tone}` }, title(`${s.name}: ${format(p.y)} · ${xFormat(p.x)}`)));
  });
  return svg;
}

/** Vertical bars. bars: [{ label, value, tone? }]. */
export function barChart({ bars, label, format = compact, height = 180 }) {
  const W = 720, H = height, m = { l: 48, r: 12, t: 12, b: 28 };
  const svg = frame(W, H, label);
  if (!bars.length || bars.every((b) => !b.value)) { svg.append(el("text", { x: W / 2, y: H / 2, class: "chart-empty", "text-anchor": "middle" }, document.createTextNode("No data in this range"))); return svg; }
  const y1 = nice(Math.max(...bars.map((b) => b.value)));
  const slot = (W - m.l - m.r) / bars.length, bw = Math.min(48, slot * 0.7);
  for (let i = 0; i <= 3; i++) {
    const v = (y1 / 3) * i, y = H - m.b - (v / y1) * (H - m.t - m.b);
    svg.append(el("line", { x1: m.l, x2: W - m.r, y1: y, y2: y, class: "chart-grid" }), el("text", { x: m.l - 6, y: y + 4, class: "chart-axis", "text-anchor": "end" }, document.createTextNode(format(v))));
  }
  bars.forEach((b, i) => {
    const h = (b.value / y1) * (H - m.t - m.b), x = m.l + slot * i + (slot - bw) / 2;
    svg.append(el("rect", { x, y: H - m.b - h, width: bw, height: Math.max(0, h), rx: 3, class: `chart-bar chart-${b.tone ?? "s0"}` }, title(`${b.label}: ${format(b.value)}`)),
      el("text", { x: x + bw / 2, y: H - 8, class: "chart-axis", "text-anchor": "middle" }, document.createTextNode(b.label)));
  });
  return svg;
}

/** A horizontal stacked share bar (for token split by component, language mix...). parts: [{ label, value }]. */
export function shareBar(parts, total = parts.reduce((a, p) => a + p.value, 0)) {
  const wrap = document.createElement("div");
  wrap.className = "share";
  const bar = document.createElement("div");
  bar.className = "share-bar";
  bar.setAttribute("role", "img");
  bar.setAttribute("aria-label", parts.map((p) => `${p.label} ${Math.round((p.value / (total || 1)) * 100)}%`).join(", "));
  parts.forEach((p, i) => {
    const seg = document.createElement("span");
    seg.className = `share-seg chart-s${i % 6}`;
    seg.style.flexGrow = String(Math.max(p.value, 0.0001));      // CSSOM assignment, allowed by the CSP (an inline style attribute is not)
    seg.title = `${p.label}: ${compact(p.value)}`;
    bar.append(seg);
  });
  const legend = document.createElement("ul");
  legend.className = "share-legend";
  parts.forEach((p, i) => {
    const li = document.createElement("li");
    const dot = document.createElement("i"); dot.className = `chart-s${i % 6} chart-key`;
    li.append(dot, document.createTextNode(` ${p.label} · ${compact(p.value)}`));
    legend.append(li);
  });
  wrap.append(bar, legend);
  return wrap;
}
