import { SiteShell } from "./SiteShell";

// Only steps that were clicked through in the desktop app belong here.
const GUIDES = [
  ["Get started", [
    "Download and install the app, then create your shop in it.",
    "Sign in with your owner username and password.",
    "Under Manage, Settings, set your shop name and receipt text. An empty shop can load demo data under Manage, Backup & data, to practise with.",
  ]],
  ["Sell", [
    "Open Sell, New sale. Tap products to add them, or search for them.",
    "Change quantities, pick a customer and add a discount if needed.",
    "Press Charge, enter the amount paid and complete the sale. To leave a balance, tick the partial payment box.",
  ]],
  ["Follow up a sale", [
    "Open Sell, Past sales, find the receipt and choose it.",
    "From there you can add a payment against a balance, print the receipt, return items or void the sale.",
  ]],
  ["Stock and purchases", [
    "Stock, Products holds your catalogue and prices.",
    "Record purchase adds stock that arrives from a supplier.",
    "Under Stock changes, use Adjust stock to correct a count and record the reason.",
  ]],
  ["Your own lists (owner, under Manage, Lists)", [
    "Create a list, then add fields such as text, money, dropdown, image, file or a link to customers.",
    "To import a CSV or Excel file, press Preview to check it, then Import now to save it. Lists export as Excel or CSV.",
    "Use Design to rename or archive fields, set staff access, or switch on a public form.",
  ]],
  ["Reports and staff", [
    "Money, Reports covers summary, sales, top products, outstanding balances, expenses and stock.",
    "The owner adds, edits and switches off staff under Manage, Staff.",
    "A wrong expense is corrected or reversed under Money, Expenses; the original stays on record.",
    "Archived records can be brought back from the Recycle bin.",
  ]],
];

export default function DocsPage() {
  return (
    <SiteShell title="Docs">
      {GUIDES.map(([title, steps]) => (
        <section key={title}>
          <h2>{title}</h2>
          <ol>{steps.map((step) => <li key={step}>{step}</li>)}</ol>
        </section>
      ))}
    </SiteShell>
  );
}
