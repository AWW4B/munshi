import { useState } from "react";
import { useParams } from "react-router-dom";
import { endpoints } from "../api/endpoints";
import { useResource } from "../hooks/useResource";
import { Spinner, ErrorBanner, EmptyState } from "../components/ui/Feedback";
import { Button } from "../components/ui/Button";

/**
 * Public shareable form (no sign-in): renders the fields the owner enabled
 * for a list and submits directly into it. Honeypot field included.
 */
export default function PublicFormPage() {
  const { tname } = useParams();
  const [values, setValues] = useState({});
  const [website, setWebsite] = useState(""); // honeypot — humans never see it
  const [done, setDone] = useState(null);
  const [busy, setBusy] = useState(false);

  // fetched without auth on purpose (the endpoint is public)
  const query = useResource(
    () => endpoints.publicFormConfig(tname), [tname]);

  if (query.loading) return <div className="site"><Spinner /></div>;
  if (query.error) {
    return (
      <div className="public-shell">
        <ErrorBanner error={query.error} />
      </div>
    );
  }

  const form = query.data;
  const set = (col) => (event) =>
    setValues((v) => ({ ...v, [col]: event.target.value }));

  const submit = async (event) => {
    event.preventDefault();
    setBusy(true);
    try {
      const result = await endpoints.submitPublicForm(tname, {
        ...values,
        _website: website,
      });
      setDone(result.message || "Thank you. The shop has your request.");
    } catch (err) {
      query.refetch();
      alert(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="site public">
      <h1>{form.title || form.table.name}</h1>
      <p className="shop">{form.table.name}</p>
      {done ? (
        <div className="done" role="status"><strong>Received.</strong> <span>{done}</span></div>
      ) : (
        <form onSubmit={submit}>
          {form.fields.map((field) => (
            <div className="field" key={field.col_name}>
              <label htmlFor={`f-${field.col_name}`}>{field.name}{field.required ? " (needed)" : ""}</label>
              {field.ftype === "dropdown" ? (
                <select id={`f-${field.col_name}`} value={values[field.col_name] ?? ""} required={field.required} onChange={set(field.col_name)}>
                  <option value="" />
                  {field.choices.map((choice) => <option key={choice} value={choice}>{choice}</option>)}
                </select>
              ) : (
                <input id={`f-${field.col_name}`}
                  type={{ phone: "tel", email: "email", number: "number", currency: "number", datetime: "datetime-local" }[field.ftype] ?? "text"}
                  inputMode={{ phone: "tel", number: "decimal", currency: "decimal" }[field.ftype]}
                  placeholder={field.ftype === "date" ? "Day Month Year" : undefined}
                  value={values[field.col_name] ?? ""} required={field.required} onChange={set(field.col_name)} />
              )}
            </div>
          ))}
          {/* honeypot: hidden from humans, filled by bots */}
          <input tabIndex={-1} autoComplete="off" aria-hidden="true" value={website} onChange={(event) => setWebsite(event.target.value)}
            name="_website" style={{ position: "absolute", left: "-9999px", height: 0 }} />
          <button type="submit" className="s-btn s-btn--big" style={{ width: "100%" }} disabled={busy}>{busy ? "Sending…" : "Send request"}</button>
        </form>
      )}
    </div>
  );
}
