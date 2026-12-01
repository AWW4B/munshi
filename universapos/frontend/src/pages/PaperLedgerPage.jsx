import { useState } from "react";
import { Link } from "react-router-dom";
import { endpoints } from "../api/endpoints";
import { useResource } from "../hooks/useResource";
import { useToast } from "../context/ToastContext";
import { useConfirm } from "../context/ConfirmContext";
import { Spinner, ErrorBanner, EmptyState } from "../components/ui/Feedback";
import { Button } from "../components/ui/Button";
import { formatDateTime } from "../lib/format";

/** Pictures of old paper ledger pages, turned into customer udhaar after the Owner has checked every line. */
export default function PaperLedgerPage() {
  const toast = useToast();
  const [open, setOpen] = useState(null);
  const [busy, setBusy] = useState("");
  const { data, loading, error, refetch } = useResource(() => endpoints.ledgerPages(), []);

  if (open) return <Review id={open} onBack={() => { setOpen(null); refetch(); }} />;
  if (loading && !data) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  const add = async (files) => {
    for (const [i, file] of files.entries()) {
      setBusy(`Reading picture ${i + 1} of ${files.length}…`);
      try {
        await endpoints.addLedgerPage(await smaller(file));
      } catch (err) {
        toast.error(`${file.name}: ${err.message}`);
      }
    }
    setBusy("");
    refetch();
  };

  return (
    <>
      <div><Link to="/customers">‹ Customers</Link></div>
      <div className="page-head">
        <h2 className="grow">Import paper register</h2>
        <label className="btn btn--primary">
          Add pictures
          <input type="file" accept="image/jpeg,image/png" multiple className="visually-hidden" disabled={Boolean(busy)}
            onChange={(e) => { const files = [...e.target.files]; e.target.value = ""; if (files.length) add(files); }} />
        </label>
      </div>
      <ol className="steps">
        <li><strong>Add a photo</strong> of one page, clear and straight. The owner’s paired phone can take it too.</li>
        <li><strong>Check each line</strong>: type the entries while looking at the picture,
          or press Read online for paid drafts.{data.reader ? ` A reader on this computer (${data.reader.join(" and ")}) also drafts printed pages.` : ""}</li>
        <li><strong>Import</strong> the lines you ticked. Only then do balances change.</li>
      </ol>
      {busy && <p role="status">{busy}</p>}
      {data.items.length === 0 ? <EmptyState title="No pages added yet." /> : (
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Picture</th><th>Added</th><th>Entries</th><th>Imported</th><th /></tr></thead>
            <tbody>
              {data.items.map((p) => (
                <tr key={p.id}>
                  <td>{p.filename}</td><td>{formatDateTime(p.created_at)}</td><td>{p.entries}</td><td>{p.imported}</td>
                  <td><Button variant="ghost" size="sm" aria-label={`Check page ${p.id}`} onClick={() => setOpen(p.id)}>Check</Button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

// A phone photo is far larger than reading needs: smaller pictures take less disk and cost less to read online.
async function smaller(file) {
  const image = await createImageBitmap(file).catch(() => null);
  if (!image || (file.size <= 1_500_000 && Math.max(image.width, image.height) <= 2200)) return file;
  const scale = Math.min(1, 2200 / Math.max(image.width, image.height));
  const canvas = Object.assign(document.createElement("canvas"),
    { width: Math.round(image.width * scale), height: Math.round(image.height * scale) });
  canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.85));
  return blob ? new File([blob], file.name.replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg" }) : file;
}

const BLANK = { date: "", name: "", customer_id: null, amount: "", type: "credit", note: "", checked: true };

function Review({ id, onBack }) {
  const toast = useToast();
  const confirm = useConfirm();
  const page = useResource(() => endpoints.ledgerPage(id), [id]);
  const customers = useResource(() => endpoints.listEntity("customers", { page_size: 200 }), []);
  const [edits, setEdits] = useState(null);
  const [pick, setPick] = useState({});
  const [busy, setBusy] = useState(false);

  if ((page.loading && !page.data) || customers.loading) return <Spinner />;
  if (page.error) return <ErrorBanner error={page.error} onRetry={page.refetch} />;
  const rows = edits ?? page.data.rows;
  const set = (i, change) => setEdits(rows.map((r, n) => (n === i ? { ...r, ...change, checked: true, flags: r.flags } : r)));
  const flag = (i, key) => setPick((p) => ({ ...p, [i]: { ...p[i], [key]: !p[i]?.[key] } }));

  const save = async () => {
    const saved = await endpoints.saveLedgerPage(id, rows);
    setEdits(null);
    await page.refetch();
    return saved;
  };
  const guard = async (work) => {
    setBusy(true);
    try {
      await work();
    } catch (err) {
      toast.error(err.message);
    }
    setBusy(false);
  };
  const readOnline = () => guard(async () => {
    if (!(await confirm({ title: "Read this page online?", message: "The picture is sent to the paid online AI service, which does not keep it. Entries not yet imported are replaced by its drafts. Check every line.", confirmLabel: "Send and read" }))) return;
    await endpoints.readLedgerOnline(id);
    setEdits(null);
    setPick({});
    await page.refetch();
    toast.success("Read online. Check every line against the picture.");
  });
  const importPicked = () => guard(async () => {
    const chosen = rows.map((_, i) => i).filter((i) => pick[i]?.take);
    if (!chosen.length) throw new Error("Tick Import beside the entries you have checked.");
    if (!(await confirm({ title: `Import ${chosen.length} entries?`, message: "They change what these customers owe. Check each against the picture first.", confirmLabel: "Import" }))) return;
    // saving keeps imported rows first, so the choices are moved to their new places
    const done = rows.filter((r) => r.imported).length;
    const fresh = rows.map((_, i) => i).filter((i) => !rows[i].imported);
    await save();
    const place = (i) => done + fresh.indexOf(i);
    await endpoints.importLedgerPage(id, {
      rows: chosen.map(place), create: chosen.filter((i) => pick[i].create).map(place), twice: chosen.filter((i) => pick[i].twice).map(place),
    });
    setPick({});
    toast.success("Imported into customer udhaar");
    await page.refetch();
  });

  return (
    <>
      <div className="page-head">
        <h2 className="grow">Check: {page.data.filename}</h2>
        <Button variant="ghost" loading={busy} onClick={readOnline}>Read online</Button>
        <Button variant="ghost" onClick={onBack}>Back to pages</Button>
      </div>
      {page.data.message && <p role="status">{page.data.message}</p>}
      <a href={`/api/ledger/pages/${id}/image`} target="_blank" rel="noreferrer">
        <img className="ledger-image" src={`/api/ledger/pages/${id}/image`} alt="The ledger page" />
      </a>
      <div className="table-wrap">
        <table className="data-table ledger-rows">
          <thead><tr><th>Import</th><th>Date</th><th>Name on paper</th><th>Customer</th><th>Entry</th><th>Amount</th><th>Note</th><th>To check</th></tr></thead>
          <tbody>
            {rows.map((r, i) => (r.imported ? (
              <tr key={i}><td><span className="tag tag--ok">imported</span></td><td>{r.date}</td><td>{r.name}</td><td /><td>{r.type === "credit" ? "Udhaar" : "Paid"}</td><td>{r.amount}</td><td>{r.note}</td><td>{r.raw}</td></tr>
            ) : (
              <tr key={i}>
                <td><input type="checkbox" aria-label={`Import entry ${i + 1}`} checked={Boolean(pick[i]?.take)} onChange={() => flag(i, "take")} /></td>
                <td><input type="date" aria-label={`Date ${i + 1}`} value={r.date || ""} onChange={(e) => set(i, { date: e.target.value })} /></td>
                <td><input aria-label={`Name ${i + 1}`} dir="auto" value={r.name || ""} onChange={(e) => set(i, { name: e.target.value, customer_id: null })} /></td>
                <td>
                  <select aria-label={`Customer ${i + 1}`} value={r.customer_id ?? ""} onChange={(e) => set(i, { customer_id: e.target.value ? Number(e.target.value) : null })}>
                    <option value="">Not chosen</option>
                    {(customers.data?.items ?? []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                  </select>
                  {!r.customer_id && <label className="check-row"><input type="checkbox" checked={Boolean(pick[i]?.create)} onChange={() => flag(i, "create")} /> New customer</label>}
                </td>
                <td>
                  <select aria-label={`Entry type ${i + 1}`} value={r.type} onChange={(e) => set(i, { type: e.target.value })}>
                    <option value="credit">Udhaar</option><option value="payment">Paid</option>
                  </select>
                </td>
                <td><input type="number" min="0" step="0.01" aria-label={`Amount ${i + 1}`} value={r.amount ?? ""} onChange={(e) => set(i, { amount: e.target.value })} /></td>
                <td><input aria-label={`Note ${i + 1}`} dir="auto" value={r.note || ""} onChange={(e) => set(i, { note: e.target.value })} /></td>
                <td>
                  {(r.flags ?? []).map((f) => <span key={f} className="tag tag--danger">{f}</span>)}
                  {r.raw && <div className="muted" dir="auto">Read: {r.raw}</div>}
                  <label className="check-row"><input type="checkbox" checked={Boolean(pick[i]?.twice)} onChange={() => flag(i, "twice")} /> Happened twice</label>
                  <Button variant="ghost" size="sm" aria-label={`Delete entry ${i + 1}`} onClick={() => { setEdits(rows.filter((_, n) => n !== i)); setPick({}); }}>Delete</Button>
                </td>
              </tr>
            )))}
          </tbody>
        </table>
      </div>
      <div className="table-actions">
        <Button variant="ghost" onClick={() => setEdits([...rows, BLANK])}>+ Add entry</Button>
        <Button variant="ghost" loading={busy} onClick={() => guard(async () => { await save(); toast.success("Corrections saved"); })}>Save corrections</Button>
        <Button loading={busy} onClick={importPicked}>Import ticked entries</Button>
      </div>
    </>
  );
}
