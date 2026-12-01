import { useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useToast } from "../../context/ToastContext";
import { Modal } from "../../components/ui/Modal";
import { Button } from "../../components/ui/Button";

const TYPES = { text: "Text", long_text: "Long text", number: "Whole number", decimal: "Number", currency: "Money", date: "Date",
  datetime: "Date and time", yesno: "Yes or no", dropdown: "Choice", phone: "Phone", email: "Email", relation: "Link to" };

/** Say what you want to keep; see the suggested lists; nothing is made until you approve. */
export function DescribeListDialog({ onClose, onCreated }) {
  const toast = useToast();
  const [words, setWords] = useState("");
  const [plan, setPlan] = useState(null);
  const [busy, setBusy] = useState(false);

  const suggest = async () => {
    if (words.trim().length < 8) return toast.error("Describe what you want to keep, in a sentence or two.");
    setBusy(true);
    try {
      setPlan(await endpoints.proposeLists({ description: words.trim(), previous: plan }));
      setWords("");
    } catch (err) {
      toast.error(err.message);
    }
    setBusy(false);
  };
  const create = async () => {
    setBusy(true);
    try {
      const { created } = await endpoints.applyLists(plan);
      toast.success(`Created: ${created.map((t) => t.name).join(", ")}`);
      onCreated();
    } catch (err) {
      toast.error(err.message);
      setBusy(false);
    }
  };

  return (
    <Modal title="Describe your records" onClose={onClose} wide>
      {plan && (
        <section aria-label="Suggested lists">
          <p>{plan.explanation}</p>
          {plan.lists.map((list) => (
            <div className="table-wrap" key={list.name}>
              <table className="data-table">
                <thead><tr><th>{list.name}</th><th>Kind</th><th>Required</th></tr></thead>
                <tbody>
                  {list.fields.map((f) => (
                    <tr key={f.name}>
                      <td>{f.name}</td>
                      <td>{TYPES[f.type] ?? f.type}{f.target ? ` ${f.target}` : ""}{f.choices ? `: ${f.choices.join(", ")}` : ""}</td>
                      <td>{f.required ? "Yes" : ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}
        </section>
      )}
      <div className="field-group">
        <label htmlFor="describe-words">{plan ? "What should change in the suggestion?" : "What do you want to keep?"}</label>
        <textarea id="describe-words" rows={3} maxLength={1000} value={words} dir="auto"
          placeholder={plan ? "" : "For example: repairs for customers, with the item, status, charge and date promised"}
          onChange={(e) => setWords(e.target.value)} />
      </div>
      <p className="muted">Your description and the names of your lists are sent to the online assistant. No records are sent.</p>
      <div className="modal-actions">
        <Button variant={plan ? "ghost" : undefined} loading={busy} onClick={suggest}>{plan ? "Change the suggestion" : "Suggest lists"}</Button>
        {plan && <Button loading={busy} onClick={create}>Create these lists</Button>}
      </div>
    </Modal>
  );
}
