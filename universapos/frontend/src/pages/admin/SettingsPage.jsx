import { useEffect, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useSettings } from "../../context/SettingsContext";
import { useToast } from "../../context/ToastContext";
import { Spinner } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";
import { METHOD_NAMES } from "../../components/ui/MethodSelect";

const FIELDS = [
  ["shop_name", "Shop name"],
  ["currency", "Currency sign"],
  ["currency_position", "Amounts are written", (form) => [["before", `${form.currency || "Rs."} 100`], ["after", `100 ${form.currency || "Rs."}`]]],
  ["default_tax_percent", "Tax on a new product (%)"],
  ["receipt_header", "Words at the top of the receipt"],
  ["receipt_footer", "Words at the bottom of the receipt"],
  ["low_stock_alert", "Low-stock alerts", () => [["1", "On"], ["0", "Off"]]],
  ["language", "Receipt and app language", () => [["en", "English"], ["ur", "Urdu"]]],
];
const EDITABLE_KEYS = FIELDS.map(([key]) => key);

/** Which ways of paying the shop accepts. */
function PaymentMethods() {
  const toast = useToast();
  const [data, setData] = useState(null);
  useEffect(() => { endpoints.paymentMethods().then(setData, (err) => toast.error(err.message)); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!data) return null;
  const toggle = async (method, on) => {
    try {
      setData(await endpoints.setPaymentMethods(on ? [...data.enabled, method] : data.enabled.filter((m) => m !== method)));
      toast.success("Saved");
    } catch (err) {
      toast.error(err.message);
    }
  };
  return (
    <fieldset className="card settings-card">
      <legend>Payment methods</legend>
      <p className="muted small">Each tick is saved at once.</p>
      {data.all.map((method) => (
        <label key={method} className="check-row">
          <input type="checkbox" checked={data.enabled.includes(method)} disabled={method === "cash"}
            onChange={(event) => toggle(method, event.target.checked)} />{" "}
          {METHOD_NAMES[method]}
        </label>
      ))}
    </fieldset>
  );
}

export default function SettingsPage() {
  const { settings, setSettings } = useSettings();
  const toast = useToast();
  const [form, setForm] = useState(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setForm(Object.fromEntries(EDITABLE_KEYS.map((key) => [key, settings?.[key] ?? ""])));
  }, [settings]);

  if (!form) return <Spinner />;
  const set = (key) => (event) => setForm((f) => ({ ...f, [key]: event.target.value }));

  const save = async () => {
    setSaving(true);
    try {
      await endpoints.updateSettings(form);
      setSettings(await endpoints.getSettings());
      toast.success("Settings saved");
    } catch (err) {
      toast.error(err.message);
    } finally {
      setSaving(false);
    }
  };

  const shown = (value) => (form.currency_position === "after"
    ? `${value} ${form.currency}` : `${form.currency} ${value}`);

  return (
    <>
      <h2>Shop details</h2>
      <div className="halves">
        <div>
          {FIELDS.map(([key, label, options]) => (
            <div key={key} className="field-group">
              <label htmlFor={`set-${key}`}>{label}</label>
              {options ? (
                <select id={`set-${key}`} value={form[key]} onChange={set(key)}>
                  {options(form).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
                </select>
              ) : <input id={`set-${key}`} value={form[key]} onChange={set(key)} />}
            </div>
          ))}
          <Button loading={saving} onClick={save}>Save settings</Button>
        </div>
        <figure className="receipt-preview" aria-label="Receipt preview">
          <figcaption className="muted small">How the receipt will read</figcaption>
          <strong>{form.shop_name || "Your shop"}</strong>
          {form.receipt_header && <p>{form.receipt_header}</p>}
          <dl className="statement">
            <div><dt>Sample item × 2</dt><dd>{shown(200)}</dd></div>
            <div className="total"><dt>Total</dt><dd>{shown(200)}</dd></div>
          </dl>
          {form.receipt_footer && <p>{form.receipt_footer}</p>}
        </figure>
      </div>

      <PaymentMethods />
    </>
  );
}
