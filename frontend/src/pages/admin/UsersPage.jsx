import { useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import { Spinner, ErrorBanner, EmptyState } from "../../components/ui/Feedback";
import { Modal } from "../../components/ui/Modal";
import { Button } from "../../components/ui/Button";

export default function UsersPage() {
  const toast = useToast();
  const { user: me } = useAuth();
  const [dialog, setDialog] = useState(null); // {} to add, a user to edit
  const { data, loading, error, refetch } = useResource(() => endpoints.listUsers(), []);

  if (loading && !data) return <Spinner />;
  if (error) return <ErrorBanner error={error} onRetry={refetch} />;

  const users = data?.users ?? [];

  return (
    <>
      <div className="page-head">
        <h2 className="grow">Staff</h2>
        <Button onClick={() => setDialog({})}>+ Add user</Button>
      </div>
      {users.length === 0 ? (
        <EmptyState title="No users" />
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>Username</th><th>Name</th><th>Role</th><th>Active</th><th /></tr>
            </thead>
            <tbody>
              {users.map((user) => (
                <tr key={user.username}>
                  <td>{user.username}</td>
                  <td>{user.display_name}</td>
                  <td><span className="tag">{user.role}</span></td>
                  <td>{user.is_active ? "Yes" : "No"}</td>
                  <td>
                    {(["cashier", "manager"].includes(user.role) || user.id === me?.id) && (
                      <Button variant="ghost" size="sm" aria-label={`Edit ${user.username}`}
                        onClick={() => setDialog(user)}>
                        Edit
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {dialog && (
        <UserDialog
          existing={dialog.id ? dialog : null}
          self={dialog.id === me?.id}
          onClose={() => setDialog(null)}
          onSaved={(message) => {
            setDialog(null);
            toast.success(message);
            refetch();
          }}
        />
      )}
    </>
  );
}

function UserDialog({ existing, self, onClose, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState({
    username: existing?.username ?? "",
    displayName: existing?.display_name ?? "",
    role: existing?.role ?? "cashier",
    active: existing ? Boolean(existing.is_active) : true,
    password: "",
  });
  const [saving, setSaving] = useState(false);
  const set = (key) => (event) => setForm((f) => ({ ...f, [key]: event.target.value }));

  const save = async () => {
    setSaving(true);
    try {
      if (existing) {
        await endpoints.updateUser(existing.id, {
          display_name: form.displayName.trim(),
          ...(self ? {} : { role: form.role, is_active: form.active }),
          ...(form.password ? { password: form.password } : {}),
        });
        // a changed password ends that user's sessions, including this one
        if (self && form.password) window.location.reload();
        onSaved("Saved");
      } else {
        await endpoints.createUser({
          username: form.username.trim(),
          display_name: form.displayName.trim(),
          role: form.role,
          password: form.password,
        });
        onSaved("User created");
      }
    } catch (err) {
      toast.error(err.message);
      setSaving(false);
    }
  };

  return (
    <Modal title={existing ? `Edit ${existing.username}` : "Add user"} onClose={onClose}>
      {!existing && (
        <div className="field-group">
          <label htmlFor="user-name">Username</label>
          <input id="user-name" value={form.username} onChange={set("username")} />
        </div>
      )}
      <div className="field-group">
        <label htmlFor="user-display">Display name</label>
        <input id="user-display" value={form.displayName} onChange={set("displayName")} />
      </div>
      <div className="field-group">
        <label htmlFor="user-role">Role</label>
        <select id="user-role" value={form.role} onChange={set("role")} disabled={self}>
          {self && !["cashier", "manager"].includes(form.role) && <option>{form.role}</option>}
          <option>cashier</option>
          <option>manager</option>
        </select>
      </div>
      {existing && (
        <label className="field-group">
          <span>
            <input type="checkbox" checked={form.active} disabled={self}
              onChange={(event) => setForm((f) => ({ ...f, active: event.target.checked }))} />{" "}
            Can sign in
          </span>
        </label>
      )}
      <div className="field-group">
        <label htmlFor="user-password">{existing ? "New password (leave empty to keep)" : "Password"}</label>
        <input id="user-password" type="password" autoComplete="new-password"
          value={form.password} onChange={set("password")} />
      </div>
      {self && <p className="muted">You cannot change your own role or switch yourself off.</p>}
      <div className="modal-actions">
        <Button loading={saving} onClick={save}>{existing ? "Save" : "Create"}</Button>
      </div>
    </Modal>
  );
}
