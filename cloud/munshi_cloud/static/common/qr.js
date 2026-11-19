// A QR code drawn as SVG elements (never as markup built from data), using the vendored generator in /common/qrcode.js
// (qrcode-generator by Kazuhiko Arase, MIT licence, header kept in that file). The generator is a classic script, so it is loaded once, on demand.
let loading = null;

function load() {
  if (window.qrcode) return Promise.resolve();
  loading ??= new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "/common/qrcode.js";
    script.onload = resolve;
    script.onerror = () => reject(new Error("The QR code library did not load."));
    document.head.append(script);
  });
  return loading;
}

export async function qrSvg(text) {
  await load();
  const qr = window.qrcode(0, "M");
  qr.addData(text);
  qr.make();
  const n = qr.getModuleCount();
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `-4 -4 ${n + 8} ${n + 8}`);
  svg.setAttribute("shape-rendering", "crispEdges");
  svg.setAttribute("class", "qr");
  svg.setAttribute("role", "img");
  const background = document.createElementNS(ns, "rect");
  for (const [k, v] of Object.entries({ x: -4, y: -4, width: n + 8, height: n + 8, fill: "#fff" })) background.setAttribute(k, v);
  svg.append(background);
  let d = "";
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (qr.isDark(r, c)) d += `M${c} ${r}h1v1h-1z`;
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", d);
  path.setAttribute("fill", "#000");
  svg.append(path);
  return svg;
}
