// Sample data for demo mode only. It is never shown in place of a shop's own data; demo mode carries a permanent banner.
// Names and numbers are invented for a small Lahore pharmacy distributor. Dates are relative to today.

const day = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return d.toISOString().slice(0, 10); };
const ts = (hoursAgo) => Date.now() / 1000 - hoursAgo * 3600;
const hash = (s) => [...s].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7);

export const SHOP = { name: "Bilal Medical Store", owner: "Bilal Ahmed", city: "Lahore", phone: "+92 300 4417 280" };

const CUSTOMERS = [
  ["Al-Shifa Pharmacy", "+92 321 8840 316", 150000, [62000, 48500, 74000], 3],
  ["Rehman Medicos", "+92 333 2210 874", 100000, [96200, 0, 0], 2],
  ["Madina Clinic", "+92 300 7731 402", 75000, [12000, 46750, 0], 6],
  ["Noor Medical Hall", "+92 345 5509 128", 120000, [20000, 0, 122300], 9],
  ["Dr. Farooq's Dispensary", "+92 312 6604 951", 50000, [23400, 0, 0], 4],
  ["City Care Pharmacy", "+92 301 9948 220", 200000, [0, 0, 0], 1],
  ["Shahid Traders", "+92 322 4417 683", 80000, [0, 27000, 40000], 12],
  ["Ghazi General Store", "+92 335 1180 547", 30000, [12800, 0, 0], 5],
  ["Zubaida Surgical", "+92 304 7752 019", 250000, [90000, 120000, 0], 2],
  ["Karim Brothers", "+92 313 3086 774", 60000, [0, 0, 0], 21],
  ["Lahore Health Point", "+92 346 8821 305", 90000, [38900, 0, 0], 7],
  ["Hira Pharmacy", "+92 302 5517 660", 25000, [5250, 0, 0], 8],
];

export function customers() {
  return CUSTOMERS.map(([name, phone, limit, [a, b, c], last]) => ({
    id: name, name, phone, credit_limit: limit, owed: a + b + c, due_0_30: a, due_31_60: b, due_over_60: c,
    last_sale_date: day(last), opted_out: name === "Karim Brothers",
  }));
}

export function customerLedger(name) {
  const rows = [];
  let balance = 0;
  const seed = hash(name);
  for (let i = 0; i < 9; i++) {
    const credit = i % 3 === 2;
    const amount = 8000 + ((seed >> (i + 2)) % 9) * 5500;
    balance += credit ? -amount : amount;
    rows.push({ date: day(60 - i * 7), kind: credit ? "Payment received" : "Sale on credit", ref: credit ? `PR-${1100 + i}` : `S-${2480 + i}`, debit: credit ? 0 : amount, credit: credit ? amount : 0 });
  }
  let running = 0;
  return rows.map((r) => { running += r.debit - r.credit; return { ...r, balance: running }; }).reverse();
}

export function daybook(date) {
  const row = (id, kind, party, ref, amount, onCredit, via, hoursAgo, note = "") => ({ id, kind, party, ref, amount, onCredit, via, at: via === "pos" ? null : ts(hoursAgo), note });
  const money_in = [
    row("pos-S-2481", "sale", "Al-Shifa Pharmacy", "S-2481", 48600, 30000, "pos", 0), row("pos-S-2482", "sale", "", "S-2482", 3250, 0, "pos", 0),
    row("pos-S-2483", "sale", "Rehman Medicos", "S-2483", 21400, 21400, "pos", 0), row("ent_a1", "payment_received", "Madina Clinic", "M-A1B2C3", 25000, 0, "munshi", 3),
    row("ent_a2", "sale", "Hira Pharmacy", "M-D4E5F6", 5250, 5250, "munshi", 2),
  ];
  const money_out = [
    row("pos-INV-77", "purchase", "Getz Pharma", "INV-77", 120000, 0, "pos", 0), row("ent_b1", "expense", "", "M-G7H8I9", 4000, 0, "munshi", 5, "Electricity"),
    row("ent_b2", "payment_made", "Abbott", "M-J1K2L3", 50000, 0, "munshi", 1),
  ];
  const sum = (rows, kind) => rows.filter((r) => r.kind === kind).reduce((a, r) => a + r.amount, 0);
  const totals = { sales: sum(money_in, "sale"), salesOnCredit: money_in.reduce((a, r) => a + r.onCredit, 0), paymentsIn: sum(money_in, "payment_received"),
                   purchases: sum(money_out, "purchase"), expenses: sum(money_out, "expense"), paymentsOut: sum(money_out, "payment_made") };
  totals.in = totals.sales + totals.paymentsIn;
  totals.out = totals.purchases + totals.expenses + totals.paymentsOut;
  return { date: date || day(0), in: money_in, out: money_out, totals, partial: false, pos: { state: "ok", message: null } };
}

export function reminders() {
  return [
    { id: "r1", customer: "Noor Medical Hall", amount: 122300, status: "Scheduled", when: "Tomorrow, 10:00 am", channel: "WhatsApp" },
    { id: "r2", customer: "Al-Shifa Pharmacy", amount: 74000, status: "Delivered", when: "2 days ago", channel: "WhatsApp" },
    { id: "r3", customer: "Shahid Traders", amount: 40000, status: "Read", when: "5 days ago", channel: "WhatsApp" },
    { id: "r4", customer: "Madina Clinic", amount: 46750, status: "Not delivered", when: "6 days ago", channel: "WhatsApp" },
  ];
}

export function entries(kind) {
  const sets = {
    sales: [
      ["Al-Shifa Pharmacy", "Panadol 500mg x 20 carton", 24000, 0, 1, "Bilal Ahmed", "voice"],
      ["Rehman Medicos", "Augmentin 625 x 8 box, Brufen 400 x 10 box", 41500, 41500, 1, "Imran Sheikh", "tap"],
      ["Madina Clinic", "ORS sachets x 12 carton", 16800, 0, 2, "Imran Sheikh", "voice"],
      ["City Care Pharmacy", "Surgical gloves x 30 box", 27000, 27000, 2, "Bilal Ahmed", "voice"],
      ["Zubaida Surgical", "Insulin pens x 40", 120000, 30000, 3, "Bilal Ahmed", "web"],
      ["Walk-in customer", "Disprin x 5 strip", 450, 450, 3, "Bilal Ahmed", "web"],
    ],
    purchases: [
      ["Indus Healthcare Distributors", "Panadol 500mg x 60 carton", 66000, 66000, 2, "Saira Khan", "web"],
      ["Karachi Pharma Supplies", "Augmentin 625 x 40 box", 118000, 60000, 5, "Saira Khan", "web"],
      ["Crescent Surgical", "Surgical gloves x 100 box", 82000, 0, 9, "Bilal Ahmed", "voice"],
    ],
    payments: [
      ["Received from Rehman Medicos", "Cash", 50000, 0, 1, "Bilal Ahmed", "voice"],
      ["Received from Lahore Health Point", "JazzCash", 20000, 0, 2, "Imran Sheikh", "tap"],
      ["Paid to Indus Healthcare Distributors", "Bank transfer", 66000, 0, 2, "Saira Khan", "web"],
      ["Received from Al-Shifa Pharmacy", "Cash", 35000, 0, 8, "Bilal Ahmed", "voice"],
    ],
    expenses: [
      ["Shop rent", "Monthly", 85000, 0, 4, "Saira Khan", "web"],
      ["Electricity bill", "LESCO", 31400, 0, 6, "Saira Khan", "web"],
      ["Transport", "Delivery van fuel", 9200, 0, 2, "Imran Sheikh", "voice"],
    ],
  };
  return (sets[kind] ?? []).map(([party, detail, total, paid, ago, by, via], i) => ({
    id: `${kind}-${i}`, date: day(ago), party, detail, total, paid, by, via,
    status: kind === "sales" || kind === "purchases" ? (paid >= total ? "Paid" : paid > 0 ? "Part paid" : "On credit") : "Recorded",
  }));
}

export function approvals() {
  return [
    { id: "a1", by: "Imran Sheikh", text: "Madina Clinic ko 10 carton Brufen udhaar par diye", party: "Madina Clinic", detail: "Brufen 400 x 10 carton, on credit", amount: 54000, limit: 50000, when: ts(1.5) },
    { id: "a2", by: "Imran Sheikh", text: "Noor Medical Hall ko 6 carton ORS", party: "Noor Medical Hall", detail: "ORS sachets x 6 carton, on credit", amount: 50400, limit: 50000, when: ts(4) },
    { id: "a3", by: "Imran Sheikh", text: "Ghazi General Store ko Dettol 24 bottle", party: "Ghazi General Store", detail: "Dettol 500ml x 24, on credit", amount: 62000, limit: 50000, when: ts(20) },
  ];
}

export function stockAll() {
  const rows = [
    ["Panadol 500mg", "Pain relief", "carton", 84, 20, 1200, 210],
    ["Brufen 400", "Pain relief", "carton", 12, 15, 5400, 140],
    ["Augmentin 625", "Antibiotics", "box", 46, 30, 5200, 95],
    ["Calpol syrup 120ml", "Syrups", "bottle", 9, 24, 310, 24],
    ["ORS sachets", "Hydration", "carton", 6, 10, 8400, 18],
    ["Disprin", "Pain relief", "strip", 260, 100, 90, 60],
    ["Surgical gloves", "Surgical", "box", 38, 25, 900, 300],
    ["Dettol 500ml", "Hygiene", "bottle", 72, 30, 560, 38],
    ["Insulin pen", "Diabetes", "pen", 15, 20, 3000, 12],
    ["Amoxil 500", "Antibiotics", "box", 4, 20, 1750, 5],
  ];
  return rows.map(([name, category, unit, quantity, low, price, expiryDays], i) => ({
    id: `p${i}`, name, sku: `MBS-${1000 + i * 7}`, category, unit, quantity, low_stock_level: low, price, next_expiry: new Date(Date.now() + expiryDays * 86400000).toISOString().slice(0, 10),
    batches: [
      { batch: `B${240 + i}A`, expiry: new Date(Date.now() + expiryDays * 86400000).toISOString().slice(0, 10), left: Math.ceil(quantity * 0.6) },
      { batch: `B${241 + i}C`, expiry: new Date(Date.now() + (expiryDays + 240) * 86400000).toISOString().slice(0, 10), left: Math.floor(quantity * 0.4) },
    ],
  }));
}

export function salesByDay() {
  const values = [182, 214, 197, 240, 168, 91, 205, 226, 248, 231, 219, 187, 103, 249];
  return values.map((v, i) => ({ date: day(13 - i), value: v * 1000 }));
}

export function slowMovers() {
  return [
    { name: "Amoxil 500", days: 38, quantity: 4, unit: "box" },
    { name: "Insulin pen", days: 24, quantity: 15, unit: "pen" },
    { name: "Calpol syrup 120ml", days: 19, quantity: 9, unit: "bottle" },
  ];
}

export function insights() {
  return [
    { id: "i1", tone: "warn", title: "Three discounts were larger than usual", body: "Imran Sheikh gave 15% or more on 3 sales this week. Your usual is under 5%.", route: "money" },
    { id: "i2", tone: "owe", title: "Money owed is rising", body: "What customers owe has grown for 4 weeks in a row. Most of it is from Zubaida Surgical.", route: "customers" },
    { id: "i3", tone: "ok", title: "Panadol is selling faster", body: "You sold 38% more Panadol than last month. Keep an eye on stock.", route: "stock" },
  ];
}

export function team() {
  return [
    { id: "u1", name: "Bilal Ahmed", role: "Owner", phone: "+92 300 4417 280", status: "Active", last_active: ts(0.2) },
    { id: "u2", name: "Imran Sheikh", role: "Salesman", phone: "+92 321 5503 117", status: "Active", last_active: ts(1.4) },
    { id: "u3", name: "Saira Khan", role: "Accountant", phone: "+92 333 6190 842", status: "Active", last_active: ts(26) },
    { id: "u4", name: "Hamza Ali", role: "Read-only", phone: "+92 345 7720 391", status: "Invited", last_active: null },
  ];
}

export function activity() {
  const rows = [
    [0.3, "Bilal Ahmed", "question", "Asked: who owes me more than 50,000?", "-"],
    [1.1, "Imran Sheikh", "entry", "Sale to Madina Clinic, Rs 54,000, waiting for approval", "Tap"],
    [1.6, "Bilal Ahmed", "entry", "Sale to Al-Shifa Pharmacy, Rs 24,000, saved", "Spoken yes"],
    [3, "Bilal Ahmed", "command", "Reminder sent to Al-Shifa Pharmacy, Rs 74,000", "Spoken yes"],
    [5, "Saira Khan", "entry", "Purchase from Indus Healthcare Distributors, Rs 66,000, saved", "Tap"],
    [8, "Bilal Ahmed", "undo", "Undone: payment received from Rehman Medicos, Rs 5,000", "Spoken yes"],
    [27, "Bilal Ahmed", "security", "Credit limit for Noor Medical Hall changed to Rs 120,000", "PIN"],
    [30, "Saira Khan", "import", "Imported 312 customers and 1,840 sales from stock-book.xlsx", "Tap"],
    [52, "Bilal Ahmed", "question", "Asked: aaj ki bikri", "-"],
    [74, "Imran Sheikh", "entry", "Payment received from Lahore Health Point, Rs 20,000, saved", "Tap"],
  ];
  return rows.map(([h, who, kind, text, confirmed], i) => ({ id: `ac${i}`, at: ts(h), who, kind, text, confirmed, model: kind === "question" || kind === "entry" ? "munshi-planner 2026.11.3" : "-" }));
}

export function plan() {
  return {
    name: "Pilot", price: "Free during the pilot", quota: 1000, used: 214, renews: "1 December",
    ai_usage: {
      mine: { requests: 52, catalogue_requests: 40, model_requests: 12, input_tokens: 18400, output_tokens: 1600, cost_usd: 0.00372, avg_ms: 910, last_model_at: ts(2) },
      shop: { requests: 214, catalogue_requests: 177, model_requests: 37, input_tokens: 59100, output_tokens: 6200, cost_usd: 0.01243, avg_ms: 840, last_model_at: ts(1) },
      recent: [
        { id: "usage1", at: ts(2), question: "Which customer owes the most?", route: "llm", status: "ok", provider: "openai", model: "gpt-4o-mini", input_tokens: 2289, output_tokens: 104, cost_usd: 0.000406, total_ms: 2989 },
        { id: "usage2", at: ts(5), question: "sales today", route: "catalogue", status: "ok", provider: null, model: null, input_tokens: 0, output_tokens: 0, cost_usd: 0, total_ms: 42 },
      ],
    },
    invoices: [{ id: "INV-1104", period: "October 2026", amount: 0, status: "Free pilot" }, { id: "INV-1087", period: "September 2026", amount: 0, status: "Free pilot" }],
  };
}

export function connections() {
  return {
    whatsapp: { linked: true, number: SHOP.phone, templates: [{ name: "Payment reminder", status: "Approved" }, { name: "Daily briefing", status: "Approved" }, { name: "Low stock alert", status: "In review" }] },
    voice: { replyWithVoice: true, language: "ur-PK" },
  };
}

export function settings() {
  return {
    shopName: SHOP.name, city: SHOP.city, businessType: "pharmacy", trackExpiry: true,
    units: ["carton", "dozen", "strip", "box", "bottle"],
    nicknames: [{ name: "Al-Shifa Pharmacy", nick: "Shifa wale" }, { name: "Zubaida Surgical", nick: "Zubaida" }],
    approvalLimit: 50000, pinSet: false, undoMinutes: 10,
    reminders: { template: "Assalam o alaikum {name}, aap ki taraf Rs {amount} baqaya hain. Meharbani farma kar ada kar dein. - {shop}", quietFrom: "21:00", quietTo: "09:00", autoWeekly: false, maxPerWeek: 2 },
    briefing: { enabled: true, time: "08:30", channel: "WhatsApp voice note" },
    alerts: { lowStock: true, creditLimit: true, overdue: true, expiry: true },
    retention: "7days",
  };
}

export function setupSteps(shopOnline) {
  return [
    { id: "pc", label: "Connect your shop computer", done: shopOnline, route: "settings/connections" },
    { id: "wa", label: "Connect WhatsApp", done: false, route: "settings/connections" },
    { id: "team", label: "Add your team", done: false, route: "settings/team" },
    { id: "import", label: "Bring in your old records", done: false, route: "import" },
  ];
}

export function importPreview(filename) {
  return {
    file: filename,
    found: { customers: 312, products: 148, sales: 1840 },
    mapping: [
      { source: "Party Name", target: "Customer", sample: "Al-Shifa Pharmacy", confidence: "high" },
      { source: "Mobile", target: "Phone number", sample: "0321 8840316", confidence: "high" },
      { source: "Item", target: "Product", sample: "Panadol 500mg", confidence: "high" },
      { source: "Qty", target: "Quantity", sample: "20", confidence: "high" },
      { source: "Rate", target: "Price per unit", sample: "1200", confidence: "medium" },
      { source: "Balance", target: "Opening balance", sample: "74,000", confidence: "medium" },
    ],
    issues: [
      { id: "d1", kind: "Possible duplicates", text: "\"Al-Shifa Pharmacy\" and \"Al Shifa Pharmacy\" look like the same customer.", count: 6 },
      { id: "d2", kind: "Needs a decision", text: "12 sales are dated in the future. We will use today's date unless you change them.", count: 12 },
    ],
  };
}

export function scanDraft() {
  return {
    page: "Khata page, 8 November",
    rows: [
      { id: "s1", party: "Rehman Medicos", detail: "Panadol 500mg x 20 carton, on credit", amount: 24000, confidence: 0.94 },
      { id: "s2", party: "Noor Medical Hall", detail: "ORS sachets x 6 carton, on credit", amount: 50400, confidence: 0.88 },
      { id: "s3", party: "Madina Clinic", detail: "Payment received, cash", amount: 12000, confidence: 0.71 },
    ],
  };
}

export function sampleDraft(text) {
  return {
    id: `draft-${Date.now()}`,
    kind: "Sale on credit",
    party: "Bilal Medical (sample)",
    lines: [{ product: "Panadol 500mg", quantity: 20, unit: "carton", price: 1200 }],
    total: 24000,
    spoken: "Bilal Medical ko 20 carton Panadol, 1,200 rupay per carton, udhaar par. Total 24 hazaar rupay. Theek hai?",
    heard: text,
    confidence: 0.91,
  };
}

export function draftFromFields(f) {
  const lines = f.item ? [{ product: f.item, quantity: Number(f.quantity) || 1, unit: f.unit || "", price: Number(f.price) || 0 }] : [];
  const total = f.type === "sale" || f.type === "purchase" ? lines.reduce((a, l) => a + l.quantity * l.price, 0) : Number(f.amount) || 0;
  const kinds = { sale: "Sale", purchase: "Purchase", payment: "Payment received", paid: "Payment made", expense: "Expense", stock: "Stock change" };
  return { id: `draft-${Date.now()}`, kind: kinds[f.type] ?? "Entry", party: f.party || f.note || kinds[f.type], lines, total, spoken: `${kinds[f.type]}, ${f.party || ""}. Total ${total} rupay. Theek hai?`, heard: "" };
}

export function explain(topic) {
  const texts = {
    sales: "Your sales are steady this fortnight. The two quiet days were Fridays. The best day brought in about 2 lakh 49 thousand rupees.",
    owed: "Customers owe you more than last month. Most of the increase is from two customers who have not paid for over a month.",
    products: "Panadol is your best seller, followed by Augmentin. Both sold more than last month.",
  };
  return texts[topic] ?? texts.sales;
}

/* Staff console */

export function adminOverviewExtras() {
  return {
    questionsToday: 1286, failedToday: 14, p95Seconds: 4.6, confirmRejectRate: 0.062,
    series: [820, 910, 880, 1010, 1190, 1098, 1286],
  };
}

export function messaging() {
  return {
    window: { delivered: 0.973, read: 0.81, failed: 0.027 },
    templates: [
      { name: "Payment reminder", language: "Urdu", status: "Approved", sent: 4210 },
      { name: "Daily briefing", language: "Urdu", status: "Approved", sent: 1894 },
      { name: "Low stock alert", language: "Urdu", status: "In review", sent: 0 },
      { name: "Welcome and OTP", language: "English", status: "Approved", sent: 312 },
    ],
    failures: [
      { when: ts(2), shop: "Bilal Medical Store", reason: "Number not on WhatsApp" },
      { when: ts(9), shop: "Karachi Care Pharmacy", reason: "Outside 24-hour window, no template" },
    ],
  };
}

export function quality() {
  return {
    versions: { planner: "munshi-planner 2026.11.3", catalogue: "catalogue v13", prompt: "prompt 2026-11-09", asr: "ur-asr-shop 0.8" },
    metrics: [
      { label: "Question understood correctly", value: "94.1%", target: "95% or better", ok: false },
      { label: "Speech recognition word error", value: "13.2%", target: "15% or lower", ok: true },
      { label: "Reply time (p95)", value: "4.6 s", target: "8 s or lower", ok: true },
      { label: "Entries rejected after read-back", value: "6.2%", target: "Tracked", ok: true },
      { label: "Unsourced numbers in audit sample", value: "0", target: "0", ok: true },
    ],
  };
}

export function billing() {
  return {
    plans: [{ name: "Pilot", price: 0 }, { name: "Basic", price: 3500 }, { name: "Pro", price: 7500 }],
    costPerTenant: [{ name: "Bilal Medical Store", cost: 1180, price: 0 }, { name: "Karachi Care Pharmacy", cost: 940, price: 3500 }],
  };
}
