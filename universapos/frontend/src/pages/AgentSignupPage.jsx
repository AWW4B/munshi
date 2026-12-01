import { useState } from "react";
import { SiteFooter, SiteHeader } from "../components/site/SiteParts";
import { Link } from "react-router-dom";
import { endpoints } from "../api/endpoints";

/** Inline stroke icon helper (no icon font needed). */
const I = ({ size = 18, children }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="2" strokeLinecap="round"
    strokeLinejoin="round" aria-hidden="true" style={{ flexShrink: 0 }}>
    {children}
  </svg>
);

/**
 * Public signup for the STANDALONE AI Agent (pos-agent) — an AI-only account,
 * not a POS shop. Uses the home page magenta/navy design system, matching
 * /agent/install.
 * No tenant, no users, no business record is created: the account exists so
 * the agent app can sign in and use the platform's AI key, and so the platform
 * admin can see the agent and its usage.
 */
function AgentSignupPageBody() {
  const [form, setForm] = useState({
    name: "", username: "", password: "", confirm: "", email: "",
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(null);
  const [copied, setCopied] = useState("");
  const [showToken, setShowToken] = useState(false);
  const [os, setOs] = useState("bash");
  const [zipping, setZipping] = useState(false);

  const set = (key) => (event) =>
    setForm((f) => ({ ...f, [key]: event.target.value }));

  const copy = async (text, tag) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(tag);
      setTimeout(() => setCopied(""), 1600);
    } catch {
      setCopied("");
    }
  };

  // The agent app is served by this platform, so the install command always
  // points at the address the customer is using right now.
  const base = window.location.origin;
  const commands = {
    bash: `curl -fsSL ${base}/install/agent.sh | bash`,
    powershell: `irm ${base}/install/agent.ps1 | iex`,
  };

  const downloadZip = async () => {
    setError("");
    setZipping(true);
    try {
      const res = await fetch(`${base}/api/agent/package`, {
        headers: { Authorization: `Bearer ${done.token}` },
      });
      if (!res.ok) throw new Error("Could not download the agent package.");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "pos-agent.zip";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      setError(err.message);
    } finally {
      setZipping(false);
    }
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");
    if (form.password !== form.confirm) {
      setError("The two passwords do not match.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await endpoints.agentSignup({
        name: form.name.trim(),
        username: form.username.trim().toLowerCase(),
        password: form.password,
        email: form.email.trim(),
      });
      setDone(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="agi-wrap">
      <div className="agi-inner">

        {/* ---- Header & trust strip ---- */}
        <header className="agi-header">
          <div>
            <div className="agi-brandrow">
              <span className="agi-logo">
                <I size={22}>
                  <rect x="3" y="7" width="18" height="13" rx="2" />
                  <path d="M6 7V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v2" />
                  <path d="M3 12h18" />
                </I>
              </span>
              <h1 className="agi-title">Universal POS System · AI Agent</h1>
            </div>
            <p className="agi-lede">
              {done ? (
                <>
                  Account created — <b>{done.username}</b> is active. Install
                  the agent on the computer that holds your POS database, then
                  connect your database read-only.
                </>
              ) : (
                <>
                  Create your <b>AI-only account</b> — just the AI agent for
                  your existing database. No POS shop is created and none of
                  your data is uploaded.
                </>
              )}
            </p>
          </div>
          <div className="agi-badges">
            <span className="agi-badge">
              <I size={14}>
                <rect x="4" y="11" width="16" height="9" rx="2" />
                <path d="M8 11V7a4 4 0 0 1 8 0v4" />
              </I>
              Read-only database
            </span>
            <span className="agi-badge">
              <I size={14}>
                <path d="M12 3l7 3v5c0 5-3.5 8.5-7 10-3.5-1.5-7-5-7-10V6l7-3z" />
              </I>
              Zero cloud upload
            </span>
            <span className="agi-badge agi-badge--muted">
              <I size={14}>
                <circle cx="12" cy="12" r="9" />
                <path d="M3 12h18" />
              </I>
              English · Urdu · Roman Urdu
            </span>
          </div>
        </header>

        {!done ? (
          <main className="agi-grid">
            <div className="agi-col">
              <article className="agi-card">
                <div className="agi-cardhead">
                  <span className="agi-num">1</span>
                  <h2>Create your AI-only account</h2>
                </div>
                {error && (
                  <div className="agi-error" role="alert">{error}</div>
                )}
                <form className="agi-form" onSubmit={handleSubmit}
                  style={{ display: "grid", gap: 14 }}>
                  <div className="agi-f">
                    <label htmlFor="ag-name">Shop / business name</label>
                    <input id="ag-name" autoFocus required value={form.name}
                      onChange={set("name")} placeholder="e.g. Khan Store" />
                  </div>
                  <div className="agi-f">
                    <label htmlFor="ag-username">Username</label>
                    <input id="ag-username" required value={form.username}
                      autoComplete="username" onChange={set("username")}
                      placeholder="lowercase letters, digits, dots or dashes" />
                  </div>
                  <div className="agi-f">
                    <label htmlFor="ag-email">Email (optional)</label>
                    <input id="ag-email" type="email" value={form.email}
                      onChange={set("email")} placeholder="you@example.com" />
                  </div>
                  <div className="agi-f">
                    <label htmlFor="ag-password">Password (min 8 characters)</label>
                    <input id="ag-password" type="password" required minLength={8}
                      autoComplete="new-password" value={form.password}
                      onChange={set("password")} />
                  </div>
                  <div className="agi-f">
                    <label htmlFor="ag-confirm">Confirm password</label>
                    <input id="ag-confirm" type="password" required
                      autoComplete="new-password" value={form.confirm}
                      onChange={set("confirm")} />
                  </div>
                  <button type="submit" className="agi-btn" disabled={submitting}>
                    {submitting ? "Creating account..." : "Create my AI account"}
                  </button>
                </form>
              </article>
            </div>
            <aside className="agi-col">
              <article className="agi-card">
                <div className="agi-cardhead">
                  <span className="agi-num agi-num--alt">2</span>
                  <h2>What happens next</h2>
                </div>
                <ul className="agi-list">
                  <li>
                    <span className="agi-ico">
                      <I size={17}>
                        <rect x="3" y="4" width="18" height="16" rx="2" />
                        <path d="M7 9l3 3-3 3M13 15h4" />
                      </I>
                    </span>
                    <div>
                      <h3>One-line install</h3>
                      <p>
                        After signup you get a single command for the shop
                        computer. It asks for this username and password, then
                        installs and starts everything.
                      </p>
                    </div>
                  </li>
                  <li>
                    <span className="agi-ico">
                      <I size={17}>
                        <ellipse cx="12" cy="6" rx="8" ry="3" />
                        <path d="M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6" />
                        <path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3" />
                      </I>
                    </span>
                    <div>
                      <h3>Connect read-only</h3>
                      <p>
                        Auto-detect a SQLite file, fill a local MySQL /
                        PostgreSQL form, or paste a cloud URL (Supabase, Neon,
                        Railway) — then tick only the tables the assistant may
                        see.
                      </p>
                    </div>
                  </li>
                  <li>
                    <span className="agi-ico">
                      <I size={17}>
                        <path d="M4 5h16v11H9l-5 4V5z" />
                      </I>
                    </span>
                    <div>
                      <h3>Ask in your language</h3>
                      <p>
                        English, Urdu or Roman Urdu. Every answer shows the
                        single SELECT behind it, its tokens and its cost.
                      </p>
                    </div>
                  </li>
                  <li>
                    <span className="agi-ico">
                      <I size={17}>
                        <path d="M12 3l7 3v5c0 5-3.5 8.5-7 10-3.5-1.5-7-5-7-10V6l7-3z" />
                      </I>
                    </span>
                    <div>
                      <h3>Your data stays put</h3>
                      <p>
                        Nothing is uploaded anywhere. Platform admins only see
                        question counts, tokens and cost — and can switch the
                        account off under <b>Admin → AI Agents</b>.
                      </p>
                    </div>
                  </li>
                </ul>
              </article>
            </aside>
          </main>
        ) : (
          <main className="agi-grid">
            <div className="agi-col">
              <article className="agi-card">
                <div className="agi-cardhead">
                  <span className="agi-num">1</span>
                  <h2>Account created</h2>
                </div>
                {error && (
                  <div className="agi-error" role="alert">{error}</div>
                )}
                <p className="agi-note">
                  Your AI-only account <b>{done.username}</b> is active. Keep
                  this username and password — they are the only way into the
                  account. Signing in again rotates the token.
                </p>
              </article>

              <article className="agi-card">
                <div className="agi-cardhead">
                  <span className="agi-num">2</span>
                  <h2>Install the agent</h2>
                </div>
                <div className="agi-tabs" role="tablist" aria-label="Operating system">
                  <button type="button" role="tab" aria-selected={os === "bash"}
                    className={`agi-tab${os === "bash" ? " agi-tab--on" : ""}`}
                    onClick={() => setOs("bash")}>
                    <I size={15}>
                      <rect x="3" y="4" width="18" height="16" rx="2" />
                      <path d="M7 9l3 3-3 3M13 15h4" />
                    </I>
                    macOS / Linux
                  </button>
                  <button type="button" role="tab" aria-selected={os === "powershell"}
                    className={`agi-tab${os === "powershell" ? " agi-tab--on" : ""}`}
                    onClick={() => setOs("powershell")}>
                    <I size={15}>
                      <rect x="3" y="4" width="18" height="12" rx="2" />
                      <path d="M8 20h8M12 16v4" />
                    </I>
                    Windows
                  </button>
                </div>
                <div className="agi-term">
                  <code>
                    <span className="agi-prompt">{os === "bash" ? "$ " : "PS> "}</span>
                    {commands[os]}
                  </code>
                  <button type="button" className="agi-copybtn"
                    onClick={() => copy(commands[os], "cmd")}>
                    {copied === "cmd" ? (
                      <I size={16}><path d="M5 13l4 4L19 7" /></I>
                    ) : (
                      <I size={16}>
                        <rect x="9" y="9" width="11" height="11" rx="2" />
                        <path d="M5 15V5a2 2 0 0 1 2-2h10" />
                      </I>
                    )}
                    {copied === "cmd" ? "Copied!" : "Copy command"}
                  </button>
                </div>
                <p className="agi-note">
                  Paste it in {os === "bash" ? "Terminal" : "PowerShell"} on the
                  shop computer. It asks for <b>{done.username}</b> and the
                  password you just chose, installs into{" "}
                  <code className="agi-chip">~/.universapos-agent</code> and
                  opens <code className="agi-chip">http://127.0.0.1:8765</code>.
                </p>
              </article>

              <article className="agi-card agi-card--tint agi-card--row agi-offline">
                <div>
                  <div className="agi-steptitle">
                    <span className="agi-num agi-num--alt">3</span>
                    <h2>Offline / advanced</h2>
                  </div>
                  <p>
                    The ZIP is for computers without internet access or for
                    scripted setups. The API token is shown only once.
                  </p>
                  {showToken && (
                    <div className="agi-term" style={{ marginTop: 10 }}>
                      <code style={{ fontSize: 12, wordBreak: "break-all" }}>
                        {done.token}
                      </code>
                      <button type="button" className="agi-copybtn"
                        onClick={() => copy(done.token, "t")}>
                        {copied === "t" ? "Copied!" : "Copy"}
                      </button>
                    </div>
                  )}
                </div>
                <div className="agi-btnrow">
                  <button type="button" className="agi-btnline"
                    onClick={downloadZip} disabled={zipping}>
                    <I size={16}>
                      <path d="M12 4v10M7 11l5 5 5-5M5 20h14" />
                    </I>
                    {zipping ? "Preparing..." : "Download the agent ZIP"}
                  </button>
                  <button type="button" className="agi-btnline"
                    onClick={() => setShowToken(!showToken)}>
                    <I size={16}>
                      <circle cx="8" cy="15" r="4" />
                      <path d="M11 12L20 3M16 7l3 3M13 10l2 2" />
                    </I>
                    {showToken ? "Hide API token" : "Show API token"}
                  </button>
                </div>
              </article>
            </div>
            <aside className="agi-col">
              <article className="agi-card">
                <div className="agi-cardhead">
                  <span className="agi-num agi-num--alt">4</span>
                  <h2>First run on the agent</h2>
                </div>
                <ul className="agi-list">
                  <li>
                    <span className="agi-ico">
                      <I size={17}>
                        <ellipse cx="12" cy="6" rx="8" ry="3" />
                        <path d="M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6" />
                        <path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3" />
                      </I>
                    </span>
                    <div>
                      <h3>Connect your database (read-only)</h3>
                      <p>
                        Auto-detect a SQLite file, fill the local MySQL /
                        PostgreSQL form, or paste a cloud URL (Supabase, Neon,
                        Railway). Use <b>Test connection</b> before saving, then
                        tick only the tables the assistant may see.
                      </p>
                    </div>
                  </li>
                  <li>
                    <span className="agi-ico">
                      <I size={17}>
                        <path d="M4 5h16v11H9l-5 4V5z" />
                      </I>
                    </span>
                    <div>
                      <h3>Ask</h3>
                      <p>
                        Type or speak a question in English, Urdu or Roman
                        Urdu. Every answer shows the single SELECT behind it,
                        its tokens and its cost.
                      </p>
                    </div>
                  </li>
                  <li>
                    <span className="agi-ico">
                      <I size={17}>
                        <path d="M12 3l7 3v5c0 5-3.5 8.5-7 10-3.5-1.5-7-5-7-10V6l7-3z" />
                      </I>
                    </span>
                    <div>
                      <h3>Private by design</h3>
                      <p>
                        Your database never leaves that computer. Platform
                        administrators see this account under{" "}
                        <b>Admin → AI Agents</b> (questions, tokens, cost,
                        database type) and can switch it off there.
                      </p>
                    </div>
                  </li>
                </ul>
              </article>
            </aside>
          </main>
        )}

        <footer className="agi-foot">
          <Link to="/agent/install">How the install works</Link>
          {!done && <Link to="/signup">Want the complete POS? Create a shop</Link>}
          <Link to="/">Back to home</Link>
        </footer>
      </div>
    </div>
  );
}

export default function AgentSignupPage() {
  return (<div className="site"><SiteHeader /><div style={{ paddingTop: 72 }}><AgentSignupPageBody /></div><SiteFooter /></div>);
}
