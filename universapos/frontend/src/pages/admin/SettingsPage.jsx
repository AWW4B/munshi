import { useEffect, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useSettings } from "../../context/SettingsContext";
import { useToast } from "../../context/ToastContext";
import { Spinner } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";
import { METHOD_NAMES } from "../../components/ui/MethodSelect";

const EDITABLE_KEYS = [
  "shop_name",
  "currency",
  "currency_position",
  "default_tax_percent",
  "receipt_header",
  "receipt_footer",
  "low_stock_alert",
  "language",
];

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

  return (
    <>
      <h2>Settings</h2>
      <div className="card settings-card">
        {EDITABLE_KEYS.map((key) => (
          <div key={key} className="field-group">
            <label>{key.replace(/_/g, " ")}</label>
            <input value={form[key]} onChange={set(key)} />
          </div>
        ))}
        <Button className="full-width" loading={saving} onClick={save}>
          Save settings
        </Button>
      </div>

      <PaymentMethods />
    </>
  );
}
