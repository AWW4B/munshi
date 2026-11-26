import { useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useToast } from "../../context/ToastContext";
import { Spinner, ErrorBanner, EmptyState } from "../../components/ui/Feedback";
import { Modal } from "../../components/ui/Modal";
import { Button } from "../../components/ui/Button";

export default function UsersPage() {
  const toast = useToast();
  const [dialogOpen, setDialogOpen] = useState(false);
  const { data, loading, error, refetch } = useResource(() => endpoints.listUsers(), []);

  if (loading) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  const users = data?.users ?? [];

  return (
    <>
      <div className="page-head">
        <h2 className="grow">Users</h2>
        <Button onClick={() => setDialogOpen(true)}>+ Add user</Button>
      </div>
      {users.length === 0 ? (
        <EmptyState title="No users" />
      ) : (
        <table className="data-table">
          <thead>
            <tr><th>Username</th><th>Name</th><th>Role</th><th>Active</th></tr>
          </thead>
          <tbody>
            {users.map((user) => (
              <tr key={user.username}>
                <td>{user.username}</td>
                <td>{user.display_name}</td>
                <td><span className="tag">{user.role}</span></td>
                <td>{user.is_active ? "Yes" : "No"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {dialogOpen && (
        <AddUserDialog
          onClose={() => setDialogOpen(false)}
          onSaved={() => {
            setDialogOpen(false);
            toast.success("User created");
            refetch();
          }}
        />
      )}
    </>
  );
}

function AddUserDialog({ onClose, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState({
    username: "", displayName: "", role: "cashier", password: "",
  });
  const [saving, setSaving] = useState(false);
  const set = (key) => (event) => setForm((f) => ({ ...f, [key]: event.target.value }));

  const save = async () => {
    setSaving(true);
    try {
      await endpoints.createUser({
        username: form.username.trim(),
        display_name: form.displayName.trim(),
        role: form.role,
        password: form.password,
      });
      onSaved();
    } catch (err) {
      toast.error(err.message);
      setSaving(false);
    }
  };

  return (
    <Modal title="Add user" onClose={onClose}>
      <div className="field-group">
        <label>Username</label>
        <input value={form.username} onChange={set("username")} />
      </div>
      <div className="field-group">
        <label>Display name</label>
        <input value={form.displayName} onChange={set("displayName")} />
      </div>
      <div className="field-group">
        <label>Role</label>
        <select value={form.role} onChange={set("role")}>
          <option>cashier</option>
          <option>manager</option>
          <option>owner</option>
        </select>
      </div>
      <div className="field-group">
        <label>Password</label>
        <input type="password" value={form.password} onChange={set("password")} />
      </div>
      <div className="modal-actions">
        <Button loading={saving} onClick={save}>Create</Button>
      </div>
    </Modal>
  );
}
