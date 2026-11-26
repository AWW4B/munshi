import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import { Button } from "../components/ui/Button";
import { Spinner } from "../components/ui/Feedback";

/**
 * Public shop registration: creates the tenant and its Owner user, then
 * signs the new owner straight into their (empty) shop.
 */
export default function SignupPage() {
  const { status, signUp } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const [form, setForm] = useState({
    business_name: "", username: "", display_name: "", password: "",
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  if (status === "loading") return <Spinner label="Starting…" />;
  if (status === "authenticated") return <Navigate to="/dashboard" replace />;

  const set = (key) => (event) =>
    setForm((f) => ({ ...f, [key]: event.target.value }));

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      await signUp(form);
      toast.show("Your shop is ready — welcome aboard!");
      navigate("/dashboard", { replace: true });
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="login-screen">
      <div className="login-card">
        <div className="login-card__brand">Universa<em>POS</em></div>
        <p className="muted">Register your shop — it takes less than a minute</p>
        {error && (
          <div className="error-banner" role="alert">
            <span>{error}</span>
          </div>
        )}
        <form onSubmit={handleSubmit}>
          <div className="field-group">
            <label htmlFor="su-shop">Shop name</label>
            <input id="su-shop" autoFocus required value={form.business_name}
              onChange={set("business_name")}
              placeholder="e.g. Al-Madina Store" />
          </div>
          <div className="field-group">
            <label htmlFor="su-username">Owner username</label>
            <input id="su-username" required value={form.username}
              autoComplete="username" onChange={set("username")}
              placeholder="no spaces, e.g. ahmed" />
          </div>
          <div className="field-group">
            <label htmlFor="su-display">Your name (optional)</label>
            <input id="su-display" value={form.display_name}
              onChange={set("display_name")} placeholder="Ahmed Khan" />
          </div>
          <div className="field-group">
            <label htmlFor="su-password">Password (min 8 characters)</label>
            <input id="su-password" type="password" required minLength={8}
              autoComplete="new-password" value={form.password}
              onChange={set("password")} />
          </div>
          <Button type="submit" size="lg" loading={submitting}
            className="login-card__submit">
            Create my shop
          </Button>
        </form>
        <p className="muted login-card__hint">
          Already have an account? <Link to="/login">Sign in</Link>
        </p>
      </div>
    </div>
  );
}