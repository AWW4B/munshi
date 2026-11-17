// One icon family: 24px grid, 1.6px round stroke. Paths are authored here; nothing is loaded from outside.
const P = {
  mic: "M12 15a3 3 0 0 0 3-3V7a3 3 0 0 0-6 0v5a3 3 0 0 0 3 3z M6 11.5a6 6 0 0 0 12 0 M12 17.5V21",
  send: "M12 19V5 M6 11l6-6 6 6",
  plus: "M12 5v14 M5 12h14",
  today: "M4 6.5A1.5 1.5 0 0 1 5.5 5h13A1.5 1.5 0 0 1 20 6.5v12a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 18.5z M4 10h16 M9 3.5v3 M15 3.5v3",
  ask: "M20 12a8 8 0 0 1-11.7 7.1L4 20l1-4.1A8 8 0 1 1 20 12z",
  customers: "M9 11a3.2 3.2 0 1 0 0-6.4 3.2 3.2 0 0 0 0 6.4z M3.5 19.5c.5-3 2.8-4.7 5.5-4.7s5 1.7 5.5 4.7 M16 5.2a3 3 0 0 1 0 5.6 M17.5 14.9c1.8.5 3 1.9 3.3 4.6",
  money: "M4 7.5A2.5 2.5 0 0 1 6.5 5H18v3 M4 7.5v9A2.5 2.5 0 0 0 6.5 19H19a1 1 0 0 0 1-1V9a1 1 0 0 0-1-1H6.5A2.5 2.5 0 0 1 4 7.5z M16 13.5h.01",
  stock: "M4 8l8-4 8 4v8l-8 4-8-4z M4 8l8 4 8-4 M12 12v8",
  reports: "M5 20V10 M12 20V4 M19 20v-7",
  settings: "M5 7h8 M17 7h2 M5 17h2 M11 17h8 M15 4.5v5 M9 14.5v5",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14z M20 20l-4-4",
  check: "M5 12.5l4.5 4.5L19 7.5",
  x: "M6 6l12 12 M18 6L6 18",
  "chevron-right": "M9 6l6 6-6 6",
  "chevron-left": "M15 6l-6 6 6 6",
  "chevron-down": "M6 9l6 6 6-6",
  "chevron-up": "M6 15l6-6 6 6",
  "arrow-right": "M5 12h14 M13 6l6 6-6 6",
  "arrow-up-right": "M7 17L17 7 M8 7h9v9",
  bell: "M6 16.5V11a6 6 0 1 1 12 0v5.5l1.5 1.5h-15z M10 20.5a2 2 0 0 0 4 0",
  camera: "M4 8.5A1.5 1.5 0 0 1 5.5 7H8l1.2-2h5.6L16 7h2.5A1.5 1.5 0 0 1 20 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 17.5z M12 16.5a3.3 3.3 0 1 0 0-6.6 3.3 3.3 0 0 0 0 6.6z",
  upload: "M12 16V5 M7.5 9.5L12 5l4.5 4.5 M5 19h14",
  download: "M12 5v11 M7.5 11.5L12 16l4.5-4.5 M5 19h14",
  file: "M7 3.5h6.5L18 8v11.5a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1z M13.5 3.5V8H18",
  clock: "M12 20a8 8 0 1 0 0-16 8 8 0 0 0 0 16z M12 8v4.5l3 1.5",
  shield: "M12 3.5l7 2.5v5.5c0 4.2-2.9 7.3-7 9-4.1-1.7-7-4.8-7-9V6z",
  lock: "M6.5 11h11a1 1 0 0 1 1 1v6.5a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1V12a1 1 0 0 1 1-1z M8.5 11V8a3.5 3.5 0 0 1 7 0v3",
  logout: "M10 4.5H6.5a1 1 0 0 0-1 1v13a1 1 0 0 0 1 1H10 M15 8l4 4-4 4 M19 12H9.5",
  menu: "M5 7h14 M5 12h14 M5 17h14",
  speaker: "M5 10v4h3l4.5 3.5v-11L8 10z M16 9.5a3.5 3.5 0 0 1 0 5 M18.5 7a7 7 0 0 1 0 10",
  undo: "M9 8L4.5 12.5 9 17 M5 12.5h9.5a4.5 4.5 0 0 1 0 9H12",
  edit: "M4.5 19.5l1-4 10-10a2 2 0 0 1 2.8 0l.2.2a2 2 0 0 1 0 2.8l-10 10z M14 7l3 3",
  trash: "M5 7h14 M9.5 7V5h5v2 M7 7l.7 11.5a1 1 0 0 0 1 .9h6.6a1 1 0 0 0 1-.9L17 7",
  phone: "M7 4h3l1.5 4-2 1.3a10 10 0 0 0 5.2 5.2L16 12.5l4 1.5v3a2 2 0 0 1-2 2A13 13 0 0 1 5 6a2 2 0 0 1 2-2z",
  alert: "M12 4l9 15.5H3z M12 10v4.5 M12 17.2h.01",
  info: "M12 20a8 8 0 1 0 0-16 8 8 0 0 0 0 16z M12 11v5 M12 8h.01",
  filter: "M4 6h16 M7 12h10 M10 18h4",
  copy: "M8.5 8.5h9a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-9a1 1 0 0 1-1-1v-9a1 1 0 0 1 1-1z M5.5 15.5V6.5a1 1 0 0 1 1-1h9",
  share: "M12 15V4 M7.5 8.5L12 4l4.5 4.5 M6 13v5.5a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1V13",
  keyboard: "M4.5 7h15a1 1 0 0 1 1 1v8a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1z M7 10.5h.01 M10 10.5h.01 M13 10.5h.01 M16 10.5h.01 M8.5 14h7",
  user: "M12 11.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z M5 20c.6-3.3 3.3-5 7-5s6.4 1.7 7 5",
  shop: "M4 9.5l1.5-5h13l1.5 5 M4 9.5v10h16v-10 M4 9.5c0 1.4 1.1 2.5 2.5 2.5S9 10.9 9 9.5c0 1.4 1.1 2.5 2.5 2.5h1c1.4 0 2.5-1.1 2.5-2.5 0 1.4 1.1 2.5 2.5 2.5S20 10.9 20 9.5",
  pulse: "M3.5 12h4l2.5-6 4 12 2.5-6h4",
  monitor: "M4.5 5h15a1 1 0 0 1 1 1v9.5a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z M9 20h6 M12 16.5V20",
  card: "M4.5 6.5h15a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1v-9a1 1 0 0 1 1-1z M3.5 10.5h17",
  link: "M10 14a3.5 3.5 0 0 0 5 0l3-3a3.5 3.5 0 0 0-5-5l-1 1 M14 10a3.5 3.5 0 0 0-5 0l-3 3a3.5 3.5 0 0 0 5 5l1-1",
  refresh: "M19.5 12a7.5 7.5 0 1 1-2.2-5.3 M19.5 4.5v4h-4",
  globe: "M12 20a8 8 0 1 0 0-16 8 8 0 0 0 0 16z M4 12h16 M12 4c2.2 2.2 3.3 4.9 3.3 8s-1.1 5.8-3.3 8c-2.2-2.2-3.3-4.9-3.3-8S9.8 6.2 12 4z",
  scan: "M4 8V6a2 2 0 0 1 2-2h2 M16 4h2a2 2 0 0 1 2 2v2 M20 16v2a2 2 0 0 1-2 2h-2 M8 20H6a2 2 0 0 1-2-2v-2 M8 12h8",
  list: "M8 6h11 M8 12h11 M8 18h11 M4.5 6h.01 M4.5 12h.01 M4.5 18h.01",
  inbox: "M4 13.5l2-8h12l2 8 M4 13.5v5h16v-5 M4 13.5h4.5l1 2h5l1-2H20",
  trend: "M4 16l5-5 3.5 3.5L20 7 M15 7h5v5",
  more: "M6 12h.01 M12 12h.01 M18 12h.01",
  eye: "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z M12 14.8a2.8 2.8 0 1 0 0-5.6 2.8 2.8 0 0 0 0 5.6z",
  whatsapp: "M20 12a8 8 0 0 1-11.7 7.1L4 20l1-4.1A8 8 0 1 1 20 12z M9.2 8.8c.3 2.4 2.3 4.4 4.7 4.7l1-1.1-1.8-1-.9.7a3.5 3.5 0 0 1-1.7-1.7l.7-.9-1-1.8z",
  key: "M14.5 10.5a4 4 0 1 0-3.8 2.8L13 16h2v2h2v2h3v-3l-5-5.5z",
  heart: "M12 19.5s-7-4.2-7-9.5a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.3-7 9.5-7 9.5z",
  box: "M4 8l8-4 8 4v8l-8 4-8-4z M4 8l8 4 8-4",
  half: "M12 20a8 8 0 1 0 0-16 8 8 0 0 0 0 16z M12 4v16 M12 8h4.5 M12 12h6 M12 16h4.5",
  hourglass: "M7 4h10 M7 20h10 M8 4c0 4 8 4.5 8 8s-8 4-8 8 M16 4c0 4-8 4.5-8 8s8 4 8 8",
  pause: "M12 20a8 8 0 1 0 0-16 8 8 0 0 0 0 16z M10 9v6 M14 9v6",
  dot: "M12 14.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
  "arrow-down": "M12 5v14 M6 13l6 6 6-6",
  sun: "M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M12 3v2 M12 19v2 M3 12h2 M19 12h2 M5.6 5.6l1.4 1.4 M17 17l1.4 1.4 M5.6 18.4L7 17 M17 7l1.4-1.4",
  moon: "M19 14.5A7.5 7.5 0 0 1 9.5 5a7.5 7.5 0 1 0 9.5 9.5z",
  book: "M5 5.5A1.5 1.5 0 0 1 6.5 4H19v14H6.5A1.5 1.5 0 0 0 5 19.5z M5 19.5A1.5 1.5 0 0 0 6.5 21H19 M9 8h6",
  table: "M4.5 5h15a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z M3.5 10h17 M3.5 14.5h17 M10 10v9",
};

const FILLED = { stop: "M7 7h10v10H7z" };

export function iconSvg(name, size = 20, extra = "") {
  const fill = FILLED[name];
  const path = fill ?? P[name] ?? P.info;
  const dir = /^(chevron-(left|right)|arrow-right)$/.test(name) ? " icon-flip" : "";
  const cls = `icon${fill ? " icon-fill" : ""}${dir}${extra ? " " + extra : ""}`;
  const paths = path.split(" M").map((d, i) => `<path d="${i ? "M" + d : d}"/>`).join("");
  return `<svg class="${cls}" width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${paths}</svg>`;
}

export const BRAND_MARK = `<svg class="brand-mark" viewBox="0 0 64 64" aria-hidden="true"><rect width="64" height="64" rx="15" fill="#1e5a47"/><path d="M19 46V19.5l13 14.5 13-14.5V46" fill="none" stroke="#fbfaf6" stroke-width="5.2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;

export const iconNames = Object.keys(P);
