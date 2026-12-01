import { useState } from "react";
import { endpoints } from "../../api/endpoints";
import { useResource } from "../../hooks/useResource";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import { Spinner, ErrorBanner, EmptyState } from "../../components/ui/Feedback";
import { Modal } from "../../components/ui/Modal";
import { Button } from "../../components/ui/Button";

// what each role may do, in one line
const ROLES = {
  business_owner: ["Business Owner", "Everything, including other shop owners"],
  owner: ["Shop Owner", "Money, staff, settings and all records of the shop"],
  manager: ["Manager", "Sells, buys stock, sees reports and records expenses"],
  cashier: ["Cashier", "Sells, takes payments and counts their own drawer"],
};
const roleName = (name) => ROLES[name]?.[0] ?? name.replace("_", " ");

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
        <Button onClick={() => setDialog({})}>Add user</Button>
      </div>
      {users.length === 0 ? (
        <EmptyState title="No users" />
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr><th>Name</th><th>Role</th></tr>
            </thead>
            <tbody>
              {users.map((user) => {
                const mayEdit = (data?.roles ?? []).some((r) => r.name === user.role) || user.id === me?.id;
                return (
                  <tr key={user.username} className={mayEdit ? "row-click" : undefined}
                    onClick={mayEdit ? () => setDialog(user) : undefined}>
                    <td>
                      <button type="button" className="row-link" disabled={!mayEdit} aria-label={`Edit ${user.username}`}>
                        {user.display_name || user.username}
                      </button>
                      <span className="cell-sub">Signs in as {user.username}</span>
                      {!user.is_active && <span className="cell-sub bad-text">Cannot sign in</span>}
                    </td>
                    <td>{roleName(user.role)}<span className="cell-sub">{ROLES[user.role]?.[1]}</span></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {dialog && (
        <UserDialog
          existing={dialog.id ? dialog : null}
          self={dialog.id === me?.id}
          roles={(data?.roles ?? []).map((r) => r.name)}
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

function UserDialog({ existing, roles, self, onClose, onSaved }) {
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
          <input id="user-name" maxLength={64} value={form.username} onChange={set("username")} />
        </div>
      )}
      <div className="field-group">
        <label htmlFor="user-display">Display name</label>
        <input id="user-display" maxLength={120} value={form.displayName} onChange={set("displayName")} />
      </div>
      <div className="field-group">
        <label htmlFor="user-role">Role</label>
        <select id="user-role" value={form.role} onChange={set("role")} disabled={self}>
          {[...(self && !roles.includes(form.role) ? [form.role] : []), ...[...roles].sort((a, b) => (a === "cashier" ? -1 : b === "cashier" ? 1 : a.localeCompare(b)))]
            .map((name) => <option key={name} value={name}>{roleName(name)}</option>)}
        </select>
        <p className="muted small">{ROLES[form.role]?.[1]}</p>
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
        <input id="user-password" maxLength={128} type="password" autoComplete="new-password"
          value={form.password} onChange={set("password")} />
      </div>
      {self && <p className="muted">You cannot change your own role or switch yourself off.</p>}
      <div className="modal-actions">
        <Button loading={saving} onClick={save}>{existing ? "Save" : "Create"}</Button>
      </div>
    </Modal>
  );
}
