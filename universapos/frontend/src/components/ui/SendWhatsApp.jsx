import { useEffect, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useToast } from "../../context/ToastContext";
import { Button } from "./Button";

/** A button that shows the message and number, then sends it. Hidden until WhatsApp is set up. */
export function SendWhatsApp({ kind, id, label }) {
  const toast = useToast();
  const [ready, setReady] = useState(false);
  const [draft, setDraft] = useState(null);
  const [phone, setPhone] = useState("");
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const [key, setKey] = useState(() => crypto.randomUUID());
  useEffect(() => {
    endpoints.whatsappStatus().then((r) => setReady(r.ready), () => {});
  }, []);
  if (!ready) return null;

  const open = async () => {
    try {
      const preview = await endpoints.whatsappPreview(kind, id);
      setDraft(preview);
      setPhone(preview.phone);
      setSure(preview.confirmed);
      setKey(crypto.randomUUID());
    } catch (err) {
      toast.error(err.message);
    }
  };
  const send = async () => {
    setBusy(true);
    try {
      const result = await endpoints.whatsappSend({ kind, ref: id, phone, confirmed: sure, idempotency_key: key });
      if (result.status === "sent") toast.success("Sent on WhatsApp");
      else toast.error(`Not sent: ${result.error || result.status}. See Settings, WhatsApp.`);
      setDraft(null);
    } catch (err) {
      toast.error(err.message);
    }
    setBusy(false);
  };

  if (!draft) return <Button variant="ghost" size="sm" onClick={open}>{label}</Button>;
  return (
    <div className="card wa-draft" role="group" aria-label={`WhatsApp to ${draft.name}`}>
      <p dir="auto">{draft.text}</p>
      <label>WhatsApp number<input type="tel" value={phone} onChange={(e) => { setPhone(e.target.value); setSure(false); }} /></label>
      <label className="check-row">
        <input type="checkbox" checked={sure} onChange={(e) => setSure(e.target.checked)} /> This is {draft.name}&apos;s WhatsApp number
      </label>
      <div className="table-actions">
        <Button size="sm" loading={busy} disabled={!sure || !phone} onClick={send}>Send message</Button>
        <Button variant="ghost" size="sm" onClick={() => setDraft(null)}>Cancel</Button>
      </div>
    </div>
  );
}
