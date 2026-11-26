import { useEffect, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useSettings } from "../../context/SettingsContext";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import { useConfirm } from "../../context/ConfirmContext";
import { Spinner } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";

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

export default function SettingsPage() {
  const { settings, setSettings } = useSettings();
  const { user } = useAuth();
  const toast = useToast();
  const confirm = useConfirm();
  const [form, setForm] = useState(null);
  const [saving, setSaving] = useState(false);
  const [setup, setSetup] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setForm(Object.fromEntries(EDITABLE_KEYS.map((key) => [key, settings?.[key] ?? ""])));
    endpoints.setupStatus().then(setSetup).catch(() => setSetup(null));
  }, [settings]);

  const loadDemo = async () => {
    if (!(await confirm({
      title: "Load demo data?",
      message: "Adds 5 sample products, 3 customers and a few days of sales. Only possible on an empty business.",
      confirmLabel: "Load demo data",
    }))) return;
    setBusy(true);
    try {
      const result = await endpoints.loadDemoData();
      toast.success(`Demo data loaded: ${result.products} products, ${result.sales} sales`);
      setSetup(await endpoints.setupStatus());
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  };

  const restorePackage = async (file) => {
    if (!(await confirm({
      title: "Restore business package?",
      message: "This REPLACES the current database and files with the ones in the package. A safety backup of the current data is taken first. Restart the app afterwards.",
      confirmLabel: "Restore package",
      danger: true,
    }))) return;
    setBusy(true);
    try {
      const result = await endpoints.restorePackage(file);
      toast.success("Package restored. Please restart the application." +
        (result.files_restored ? ` (${result.files_restored} file(s))` : ""));
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  };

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

      <div className="card">
        <h3>Getting started</h3>
        {setup && (
          <p className="muted">
            {setup.first_run
              ? "This business is empty — try it with sample data first."
              : `${setup.products} products · ${setup.sales} sales · ${setup.custom_lists} custom list(s).`}
          </p>
        )}
        <Button
          loading={busy}
          disabled={setup ? !setup.first_run : false}
          onClick={loadDemo}
        >
          Load demo data
        </Button>
      </div>

      <div className="card">
        <h3>Business package</h3>
        <p className="muted">
          Download everything (database + uploaded files + settings) as one zip
          to move this shop to another machine, or restore a package here.
        </p>
        {/* cookie-authenticated download: the session cookie is sent automatically */}
        <a href={endpoints.packageUrl}>
          <Button variant="ghost">Download package (.zip)</Button>
        </a>{" "}
        <label style={{ display: "inline-block" }}>
          <input
            type="file"
            accept=".zip"
            style={{ display: "none" }}
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) restorePackage(file);
              event.target.value = "";
            }}
          />
          <span className="btn btn--ghost">Restore package…</span>
        </label>
      </div>
    </>
  );
}
