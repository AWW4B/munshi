import { useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useToast } from "../../context/ToastContext";
import { useConfirm } from "../../context/ConfirmContext";
import { Spinner, ErrorBanner, EmptyState } from "../../components/ui/Feedback";
import { Button } from "../../components/ui/Button";
import { formatDateTime } from "../../lib/format";

const ADVANCED = [["language", "Template language code (for example en or ur)"],
  ["country_code", "Country code added to local numbers"], ["api_version", "API version"]];

/** The shop's own WhatsApp Business account: connect it, and see what was sent. */
export default function WhatsAppPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const setup = useResource(() => endpoints.whatsappSetup(), []);
  const messages = useResource(() => endpoints.whatsappMessages(), []);
  const [form, setForm] = useState({});
  const [templates, setTemplates] = useState({});
  const [secret, setSecret] = useState("");
  const [busy, setBusy] = useState(false);

  if (setup.loading && !setup.data) return <Spinner />;
  if (setup.error) return <ErrorBanner error={setup.error} onRetry={setup.refetch} />;
  const data = setup.data;

  const save = async (extra) => {
    setBusy(true);
    try {
      await endpoints.saveWhatsapp({ ...form, templates, ...(secret ? { token: secret } : {}), ...extra });
      setSecret("");
      setForm({});
      toast.success("Saved");
      await setup.refetch();
    } catch (err) {
      toast.error(err.message);
    }
    setBusy(false);
  };
  const field = ([key, label]) => (
    <div className="field-group" key={key}>
      <label htmlFor={`wa-${key}`}>{label}</label>
      <input id={`wa-${key}`} value={form[key] ?? data[key]} onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))} />
    </div>
  );
  const copy = (text) => navigator.clipboard.writeText(text).then(
    () => toast.success("Copied"), () => toast.error("Select the words and copy them."));
  const retry = async (m) => {
    let anyway = false;
    if (m.status === "unsure") {
      anyway = await confirm({ title: "Send again?", message: `It may already have reached ${m.recipient}. Check with them first.`, confirmLabel: "Send anyway" });
      if (!anyway) return;
    }
    try {
      const result = await endpoints.retryWhatsapp(m.id, anyway);
      if (result.status === "sent") toast.success("Sent");
      else toast.error(result.error || result.status);
    } catch (err) {
      toast.error(err.message);
    }
    messages.refetch();
  };

  return (
    <>
      <div className="page-head"><h2 className="grow">WhatsApp</h2><span className={`tag ${data.ready ? "tag--ok" : ""}`}>{data.ready ? "Connected" : "Not set up"}</span></div>
      <div className="card">
        <h3>1. Your WhatsApp Business account</h3>
        <p>This uses Meta&apos;s WhatsApp Cloud API with <strong>your own</strong> account. Meta charges your account for messages
          (about USD 0.015 each for reminders and receipts in Pakistan, reported from October 2026; check Meta&apos;s current price list).
          This app charges nothing and messages go from this computer straight to Meta.</p>
        <ol>
          <li>At developers.facebook.com make an app with WhatsApp, and add your business number.</li>
          <li>Copy its Phone number ID. Make a permanent access token for a system user with permission to send messages.</li>
          <li>In WhatsApp Manager create the four templates below, category Utility, and wait for approval.</li>
        </ol>
        {field(["phone_number_id", "Phone number ID"])}
        <div className="field-group">
          <label htmlFor="wa-token">Access token {data.ready ? "(saved; fill only to replace)" : ""}</label>
          <input id="wa-token" type="password" autoComplete="off" value={secret} onChange={(e) => setSecret(e.target.value)} />
        </div>
        <details>
          <summary>Advanced</summary>
          {ADVANCED.map(field)}
        </details>
        <h3>2. Message templates</h3>
        {data.kinds.map((k) => (
          <div className="field-group" key={k.kind}>
            <label htmlFor={`wa-t-${k.kind}`}>{k.title}: template name</label>
            <input id={`wa-t-${k.kind}`} value={templates[k.kind] ?? data.templates[k.kind]} onChange={(e) => setTemplates((t) => ({ ...t, [k.kind]: e.target.value }))} />
            <p className="muted">Body to create in Meta: <code>{k.text}</code>{" "}
              <button type="button" className="link-btn" onClick={() => copy(k.text)}>Copy</button></p>
          </div>
        ))}
        <Button loading={busy} onClick={() => save()}>Save WhatsApp setup</Button>{" "}
        {data.ready && <Button variant="ghost" onClick={() => save({ disconnect: true })}>Disconnect WhatsApp</Button>}
      </div>
      <h3>Messages</h3>
      {messages.error ? <ErrorBanner error={messages.error} onRetry={messages.refetch} /> : !messages.data?.items.length ? (
        <EmptyState title="Nothing sent yet." hint="Send from a receipt, a customer's ledger or a purchase order." />
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>When</th><th>To</th><th>Kind</th><th>Status</th><th>Problem</th><th /></tr></thead>
            <tbody>
              {messages.data.items.map((m) => (
                <tr key={m.id}>
                  <td>{formatDateTime(m.created_at)}</td><td>{m.recipient}<div className="muted">+{m.to_number}</div></td><td>{m.kind}</td>
                  <td><span className={`tag ${m.status === "sent" ? "tag--ok" : "tag--danger"}`}>{m.status}</span></td>
                  <td>{m.error}</td>
                  <td>{["pending", "failed", "unsure"].includes(m.status) && <Button variant="ghost" size="sm" onClick={() => retry(m)}>Retry sending</Button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
