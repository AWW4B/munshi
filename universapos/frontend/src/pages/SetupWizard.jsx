import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { endpoints } from "../api/endpoints";
import { useResource } from "../hooks/useResource";
import { useToast } from "../context/ToastContext";
import { Spinner, ErrorBanner } from "../components/ui/Feedback";
import { Button } from "../components/ui/Button";
import { METHOD_NAMES } from "../components/ui/MethodSelect";

const STEPS = [["shop", "Your shop"], ["payments", "Payments"], ["data", "Your records"], ["finish", "Finish"]];

/** First-time setup, inside the app. Each step saves as you go; leaving and coming back keeps what was saved. */
export default function SetupWizard() {
  const progress = useResource(() => endpoints.setupProgress(), []);
  const [chosen, setChosen] = useState(null);
  const toast = useToast();
  const navigate = useNavigate();

  if (progress.loading && !progress.data) return <Spinner />;
  if (progress.error) return <ErrorBanner error={progress.error} onRetry={progress.refetch} />;
  const done = progress.data.done;
  const step = chosen ?? STEPS.find(([key]) => !done.includes(key))?.[0] ?? "finish";

  const complete = async (key) => {
    try {
      const saved = await endpoints.completeSetupStep(key);
      if (saved.finished) {
        toast.success("Setup finished");
        navigate("/dashboard");
        return;
      }
      await progress.refetch();
      setChosen(null);
    } catch (err) {
      toast.error(err.message);
    }
  };

  // finishing the earlier steps counts as setup done when one of these is chosen
  const leave = async (to) => {
    if (STEPS.slice(0, 3).every(([key]) => done.includes(key))) await complete("finish");
    else sessionStorage.setItem("upos_setup_later", "1");
    navigate(to);
  };

  return (
    <>
      <div className="page-head">
        <h2 className="grow">Set up your shop</h2>
        <Button variant="ghost" onClick={() => { sessionStorage.setItem("upos_setup_later", "1"); navigate("/dashboard"); }}>Finish later</Button>
      </div>
      <div className="segmented" role="group" aria-label="Setup steps">
        {STEPS.map(([key, label], i) => (
          <button key={key} aria-pressed={step === key} onClick={() => setChosen(key)}>
            {i + 1}. {label}{done.includes(key) ? " ✓" : ""}
          </button>
        ))}
      </div>
      <div className="card">
        {step === "shop" && <Shop onDone={() => complete("shop")} />}
        {step === "payments" && <Payments onDone={() => complete("payments")} />}
        {step === "data" && (
          <>
            <p>The app already keeps products, customers, suppliers, sales, purchases and money. Most shops need nothing more.</p>
            <p>To keep something else, such as repairs or deliveries, make your own list under Settings, Lists, or describe it there to the assistant. You can do this at any time.</p>
            <Button onClick={() => complete("data")}>Use the standard records</Button>{" "}
            <Button variant="ghost" onClick={async () => { await complete("data"); navigate("/builder"); }}>Make my own list now</Button>
          </>
        )}
        {step === "finish" && (
          <>
            <p>Your shop is ready. What next?</p>
            <div className="table-actions">
              <Button onClick={() => leave("/products")}>Add products</Button>
              <Button variant="ghost" onClick={() => leave("/users")}>Add staff</Button>
              <Button variant="ghost" onClick={() => leave("/backups")}>Back up now</Button>
            </div>
            {STEPS.slice(0, 3).some(([key]) => !done.includes(key)) && <p className="muted">Complete the earlier steps first.</p>}
            <Button variant="ghost" disabled={STEPS.slice(0, 3).some(([key]) => !done.includes(key))} onClick={() => complete("finish")}>Finish setup</Button>
          </>
        )}
      </div>
    </>
  );
}

function Shop({ onDone }) {
  const toast = useToast();
  const { data, loading, error, refetch } = useResource(() => endpoints.getSettings(), []);
  const [form, setForm] = useState({});
  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;
  const value = (key, fallback = "") => form[key] ?? data[key] ?? fallback;
  const field = (key, label, fallback, props) => (
    <div className="field-group">
      <label htmlFor={`setup-${key}`}>{label}</label>
      <input id={`setup-${key}`} value={value(key, fallback)} onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))} {...props} />
    </div>
  );
  const save = async (event) => {
    event.preventDefault();
    const entry = {
      shop_name: value("shop_name").trim(), currency: value("currency", "Rs.").trim(),
      default_tax_percent: value("default_tax_percent", "0"), receipt_footer: value("receipt_footer"),
    };
    const tax = Number(entry.default_tax_percent);
    if (!entry.shop_name || !entry.currency) return toast.error("Enter the shop name and the currency.");
    if (entry.default_tax_percent === "" || !(tax >= 0 && tax <= 100)) return toast.error("Tax must be a number from 0 to 100.");
    try {
      await endpoints.updateSettings(entry);
      await onDone();
    } catch (err) {
      toast.error(err.message);
    }
  };
  return (
    <form onSubmit={save}>
      {field("shop_name", "Shop name (printed on receipts)", "")}
      {field("currency", "Currency", "Rs.")}
      {field("default_tax_percent", "Usual tax % (0 if none)", "0", { type: "number", min: 0, max: 100 })}
      {field("receipt_footer", "Line at the bottom of receipts (optional)", "")}
      <Button type="submit">Save and continue</Button>
    </form>
  );
}

function Payments({ onDone }) {
  const toast = useToast();
  const { data, loading, error, refetch } = useResource(() => endpoints.paymentMethods(), []);
  const [picked, setPicked] = useState(null);
  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;
  const enabled = picked ?? data.enabled;
  const save = async () => {
    try {
      await endpoints.setPaymentMethods(enabled);
      await onDone();
    } catch (err) {
      toast.error(err.message);
    }
  };
  return (
    <>
      <p>How do customers pay you?</p>
      {data.all.map((method) => (
        <label key={method} className="check-row">
          <input type="checkbox" disabled={method === "cash"} checked={enabled.includes(method)}
            onChange={(e) => setPicked(e.target.checked ? [...enabled, method] : enabled.filter((m) => m !== method))} />{" "}
          {METHOD_NAMES[method]}
        </label>
      ))}
      <Button onClick={save}>Save and continue</Button>
    </>
  );
}
