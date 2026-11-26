import { useEffect, useRef, useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useToast } from "../../context/ToastContext";
import { Modal } from "../../components/ui/Modal";
import { Button } from "../../components/ui/Button";
import { Spinner } from "../../components/ui/Feedback";

/**
 * CSV / Excel import wizard: upload → preview (with duplicate detection) →
 * optional manual column mapping → import.
 */
export function ImportDialog({ tname, fields, onClose, onImported }) {
  const toast = useToast();
  const fileRef = useRef(null);
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [mapping, setMapping] = useState({});   // csv column index -> field name
  const [headers, setHeaders] = useState([]);
  const [dupField, setDupField] = useState("");
  const [dupAction, setDupAction] = useState("skip");
  const [busy, setBusy] = useState(false);
  const editableFields = fields.filter(
    (f) => f.ftype !== "autonumber" && f.ftype !== "calculated");

  const runPreview = async () => {
    if (!file) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("preview", "1");
      if (dupField) fd.append("dup_field", dupField);
      const result = await endpoints.importRecords(tname, fd);
      setPreview(result);
    } catch (err) {
      toast.error(err.message);
    } finally {
      setBusy(false);
    }
  };

  // read the header row locally for the mapping UI
  useEffect(() => {
    if (!file) return;
    if (file.name.toLowerCase().endsWith(".xlsx")) {
      setHeaders([]);   // mapping uses backend preview; keep simple for xlsx
      return;
    }
    file.text().then((text) => {
      const firstLine = text.split(/\r?\n/)[0] ?? "";
      setHeaders(firstLine.split(",").map((h) => h.trim().replace(/^"|"$/g, "")));
    });
  }, [file]);

  const doImport = async () => {
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const hasCustom = Object.keys(mapping).some((k) => mapping[k]);
      if (hasCustom) fd.append("mapping", JSON.stringify(mapping));
      if (dupField) {
        fd.append("dup_field", dupField);
        fd.append("dup_action", dupAction);
      }
      const result = await endpoints.importRecords(tname, fd);
      toast.success(`Imported ${result.imported} record(s)` +
        (result.skipped_dups ? `, skipped ${result.skipped_dups} duplicate(s)` : ""));
      onImported();
    } catch (err) {
      toast.error(err.message);
      setBusy(false);
    }
  };

  return (
    <Modal title="Import records" onClose={onClose} wide>
      <div className="field-group">
        <label>CSV or Excel (.xlsx) file</label>
        <input
          ref={fileRef}
          type="file"
          accept=".csv,.xlsx,text/csv"
          onChange={(event) => {
            setFile(event.target.files?.[0] ?? null);
            setPreview(null);
          }}
        />
      </div>

      {headers.length > 0 && (
        <div className="field-group">
          <label>Column mapping (optional — matching names are auto-detected)</label>
          <table className="data-table">
            <thead><tr><th>File column</th><th>List field</th></tr></thead>
            <tbody>
              {headers.map((h, i) => (
                <tr key={i}>
                  <td>{h || `Column ${i + 1}`}</td>
                  <td>
                    <select
                      value={mapping[i] ?? ""}
                      onChange={(event) =>
                        setMapping((m) => ({ ...m, [i]: event.target.value }))}
                    >
                      <option value="">(skip)</option>
                      {editableFields.map((f) => (
                        <option key={f.col_name} value={f.name}>{f.name}</option>
                      ))}
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="field-group">
        <label>Duplicate check on</label>
        <select value={dupField} onChange={(e) => setDupField(e.target.value)}>
          <option value="">(none)</option>
          {editableFields.map((f) => (
            <option key={f.col_name} value={f.col_name}>{f.name}</option>
          ))}
        </select>
      </div>
      {dupField && (
        <div className="field-group">
          <label>If a duplicate is found</label>
          <select value={dupAction} onChange={(e) => setDupAction(e.target.value)}>
            <option value="skip">Skip that row</option>
            <option value="error">Cancel the import</option>
          </select>
        </div>
      )}

      {busy && <Spinner />}

      {preview && (
        <div className="card">
          <p>
            <strong>{preview.rows}</strong> row(s) ready ·{" "}
            <span className={preview.error_count ? "tag tag--danger" : "tag tag--ok"}>
              {preview.error_count} error(s)
            </span>{" "}
            {dupField && (
              <span className={preview.dup_count ? "tag" : "tag tag--ok"}>
                {preview.dup_count} duplicate(s)
              </span>
            )}
          </p>
          {preview.dup_count > 0 && preview.dup_samples?.length > 0 && (
            <p className="muted">Duplicates like: {preview.dup_samples.join(", ")}</p>
          )}
          {(preview.errors ?? []).slice(0, 5).map((e) => (
            <p key={e.row} className="muted">Row {e.row}: {e.error}</p>
          ))}
        </div>
      )}

      <div className="modal-actions">
        <Button variant="ghost" onClick={runPreview} disabled={!file || busy}>
          Preview
        </Button>
        <Button onClick={doImport} disabled={!file || busy || !preview}>
          Import now
        </Button>
      </div>
    </Modal>
  );
}