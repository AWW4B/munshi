import { SiteShell } from "./SiteShell";

// Only steps that were clicked through in the desktop app belong here.
const GUIDES = [
  ["Get started", [
    "Create your shop on this website, then download and install the app.",
    "Sign in with your owner username and password.",
    "In Settings, set your shop name and receipt text. An empty shop can load demo data there to practise with.",
  ]],
  ["Sell", [
    "Open Sale. Tap products to add them, or search for them.",
    "Change quantities, pick a customer and add a discount if needed.",
    "Press Charge, enter the amount paid and complete the sale. To leave a balance, tick the partial payment box.",
  ]],
  ["Follow up a sale", [
    "Open Sales and choose a receipt.",
    "From there you can add a payment against a balance, print the receipt, return items or void the sale.",
  ]],
  ["Stock and purchases", [
    "Products holds your catalogue and prices.",
    "Record purchase adds stock that arrives from a supplier.",
    "On Stock, use Adjust stock to correct a count and record the reason.",
  ]],
  ["Business Builder (owner)", [
    "Create a list, then add fields such as text, money, dropdown, image, file or a link to customers.",
    "To import a CSV or Excel file, press Preview to check it, then Import now to save it. Lists export as Excel or CSV.",
    "Use Design to rename or archive fields, set staff access, or switch on a public form.",
  ]],
  ["Reports and staff", [
    "Reports covers summary, sales, top products, outstanding balances, expenses and stock.",
    "The owner adds staff under Users and chooses owner, manager or cashier.",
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
