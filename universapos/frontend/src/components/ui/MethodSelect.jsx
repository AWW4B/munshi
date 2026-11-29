import { useEffect, useState } from "react";
import { endpoints } from "../../api/endpoints";

export const METHOD_NAMES = {
  cash: "Cash", card: "Card", bank: "Bank transfer", wallet: "Wallet", jazzcash: "JazzCash", easypaisa: "Easypaisa",
};

export const MOVE_NAMES = {
  "sales and udhaar received": "Sales and udhaar received", "customer refunds": "Customer refunds", "change given": "Change given",
  expenses: "Expenses", "other income": "Other income", "paid to suppliers": "Paid to suppliers",
  "purchases paid": "Purchases paid", "purchase refund": "Money back from suppliers", drawer: "Cash added or taken out",
};

/** The payment methods this shop accepts (chosen under Settings). */
export function MethodSelect({ value, onChange, id, label = "Payment method" }) {
  const [enabled, setEnabled] = useState(["cash"]);
  useEffect(() => {
    endpoints.paymentMethods().then((reply) => setEnabled(reply.enabled), () => {});
  }, []);
  return (
    <select id={id} aria-label={id ? undefined : label} value={value} onChange={(event) => onChange(event.target.value)}>
      {[...new Set([...enabled, value])].map((method) => (
        <option key={method} value={method}>{METHOD_NAMES[method] ?? method}</option>
      ))}
    </select>
  );
}
