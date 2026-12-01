import { useState } from "react";
import { Link } from "react-router-dom";
import { SitePage } from "../../components/site/SiteParts";

const PROBLEMS = [
  ["I cannot reach the server", "Check the computer's internet, then close the app and open it again."],
  ["Too many failed sign-ins", "Wait for the time shown, then try again. Forgot the password? Use Forgot password with your recovery code."],
  ["I need a backup restored", "Settings, Backup & data, press More beside the copy, then Restore. A safety copy is made first."],
];

export default function SupportPage() {
  const [form, setForm] = useState({ name: "", contact: "", message: "" });
  const [state, setState] = useState({ busy: false, sent: false, error: "" });
  const set = (key) => (event) => setForm((f) => ({ ...f, [key]: event.target.value }));

  const send = async (event) => {
    event.preventDefault();
    setState({ busy: true, sent: false, error: "" });
    try {
      const response = await fetch("/cloud/v1/support", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(form) });
      if (!response.ok) throw new Error((await response.json().catch(() => null))?.detail || "The message did not go. Try again in a moment.");
      setForm({ name: "", contact: "", message: "" });
      setState({ busy: false, sent: true, error: "" });
    } catch (err) {
      setState({ busy: false, sent: false, error: err.message });
    }
  };

  return (
    <SitePage>
      <h1>Support</h1>
      <form id="contact" className="support" onSubmit={send}>
        {state.sent && <p className="support__ok" role="status">Sent. We will reply on the contact you gave.</p>}
        {state.error && <p className="alert" role="alert">{state.error}</p>}
        <div className="field"><label htmlFor="sp-name">Your name</label>
          <input id="sp-name" maxLength={80} autoComplete="name" placeholder="Ahmed Khan" value={form.name} onChange={set("name")} /></div>
        <div className="field"><label htmlFor="sp-contact">Email or phone</label>
          <input id="sp-contact" required maxLength={120} autoComplete="email" placeholder="ahmed@example.com or 0300 1234567" value={form.contact} onChange={set("contact")} /></div>
        <div className="field"><label htmlFor="sp-message">What do you need?</label>
          <textarea id="sp-message" required rows={6} maxLength={2000} placeholder="Tell us what happened, and on which screen." value={form.message} onChange={set("message")} /></div>
        <button type="submit" className="s-btn s-btn--big" disabled={state.busy}>{state.busy ? "Sending…" : "Send message"}</button>
      </form>

      <h2>Quick fixes</h2>
      {PROBLEMS.map(([title, text]) => (
        <details key={title}><summary>{title}</summary><p>{text}</p></details>
      ))}
      <p style={{ marginTop: 24 }}>Every screen is explained in the <Link to="/guides" className="s-link">docs</Link>.</p>
    </SitePage>
  );
}
