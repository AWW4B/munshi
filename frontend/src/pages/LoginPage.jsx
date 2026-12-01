import { useEffect, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { Button } from "../components/ui/Button";
import { RecoverForm } from "../components/RecoverForm";
import { Spinner } from "../components/ui/Feedback";
import { LOCAL_SHOP, SITE } from "../lib/site";
import { api } from "../api/client";

export default function LoginPage() {
  const { status, signIn } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [shops, setShops] = useState([]); // set when username is ambiguous (409)
  const [shopId, setShopId] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [forgot, setForgot] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  // 403 + agent_account: the username is an AI-only Agent account, which has
  // no shop and therefore no POS login — explain where it does sign in.
  const [agentAccount, setAgentAccount] = useState(false);

  const redirectTo = location.state?.from ?? "/dashboard";

  // A new installation has only the built-in business (#1): go to shop creation.
  const [noShopYet, setNoShopYet] = useState(false);
  useEffect(() => {
    if (!LOCAL_SHOP) return;
    api.get("/api/auth/shops").then(
      (d) => setNoShopYet(d.has_shop === false),
      () => {}, // the sign-in form reports an unreachable server itself
    );
  }, []);

  if (status === "loading") return <Spinner label="Starting…" />;
  if (status === "authenticated") return <Navigate to={redirectTo} replace />;
  if (noShopYet) return <Navigate to="/signup" replace />;
  if (forgot) return <RecoverForm onClose={() => setForgot(false)} />;

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");
    setAgentAccount(false);
    setSubmitting(true);
    try {
      await signIn(username.trim(), password, shopId ? Number(shopId) : null);
      navigate(redirectTo, { replace: true });
    } catch (err) {
      const detail = err?.payload?.detail ?? {};
      if (detail?.agent_account) {
        setAgentAccount(true);
      } else {
        setError(err.message);
        if (err?.status === 409 && Array.isArray(detail?.shops)) {
          setShops(detail.shops);
        }
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="login-screen">
      <div className="login-card">
        <div className="login-card__brand">Universal <em>POS</em> System</div>
        <p className="muted">Sign in to your shop</p>
        {agentAccount && (
          <div className="login-note" role="status">
            <b>This account belongs to the AI Agent app, not the POS.</b>
            <p>
              AI-only accounts have no shop, so there is nothing to sign in to
              here. On the computer where your POS database lives, open the
              agent and sign in under <b>AI engine</b>:
              {" "}<code>http://127.0.0.1:8765</code>
            </p>
            <p className="muted">
              Running the platform? Supervise agents with the platform
              administrator login, under <b>Admin → AI Agents</b>.
            </p>
            <a href={`${SITE}/agent/signup`} className="login-note__link">
              Create an AI-only account <span aria-hidden>&#8594;</span>
            </a>
          </div>
        )}
        {error && (
          <div className="error-banner" role="alert">
            <span>{error}</span>
          </div>
        )}
        <form onSubmit={handleSubmit}>
          <div className="field-group">
            <label htmlFor="login-username">Username</label>
            <input
              id="login-username" maxLength={64}
              autoComplete="username"
              autoFocus
              value={username}
              onChange={(event) => setUsername(event.target.value)}
            />
          </div>
          {shops.length > 0 && (
            <div className="field-group">
              <label htmlFor="login-shop">Your shop</label>
              <select id="login-shop" value={shopId}
                onChange={(event) => setShopId(event.target.value)} required>
                <option value="">Select your shop…</option>
                {shops.map((s) => (
                  <option key={s.id} value={s.id}>{s.name}</option>
                ))}
              </select>
            </div>
          )}
          <div className="field-group">
            <label htmlFor="login-password">Password</label>
            <input
              id="login-password" maxLength={128}
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
            <label className="check-row">
              <input type="checkbox" checked={showPassword} onChange={(e) => setShowPassword(e.target.checked)} /> Show password
            </label>
          </div>
          <Button type="submit" size="lg" loading={submitting} className="login-card__submit">
            Sign in
          </Button>
        </form>
        {LOCAL_SHOP && (
          <p className="login-card__hint">
            <button type="button" className="btn btn--ghost btn--sm" onClick={() => setForgot(true)}>Forgot password?</button>
          </p>
        )}
        {!LOCAL_SHOP && (
          <p className="muted login-card__hint">
            New shop? <Link to="/signup">Create your shop</Link>
          </p>
        )}
        <p className="muted login-card__hint login-card__hint--tiny">
          <a href={`${SITE}/agent/signup`}>AI Agent customers</a> sign in from the agent app.
        </p>
      </div>
    </div>
  );
}
