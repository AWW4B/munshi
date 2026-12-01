import { useState } from "react";
import { SiteFooter, SiteHeader } from "../components/site/SiteParts";
import { Link } from "react-router-dom";

/** Inline stroke icon helper (no icon font needed). */
const I = ({ size = 18, children }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="2" strokeLinecap="round"
    strokeLinejoin="round" aria-hidden="true" style={{ flexShrink: 0 }}>
    {children}
  </svg>
);

/**
 * Public install guide for the standalone AI Agent (pos-agent) — uses the
 * home page magenta/navy design system so the agent flow matches the rest of
 * the marketing surface. The install commands always point at the
 * address the customer is browsing right now, so they work on localhost,
 * LAN or a public tunnel alike.
 */
function AgentInstallPageBody() {
  // the visitor's own system first
  const [os, setOs] = useState(() => (/Win/i.test(navigator.userAgent) ? "powershell" : "bash"));
  const [copied, setCopied] = useState(false);

  const base = window.location.origin;
  const commands = {
    bash: `curl -fsSL ${base}/install/agent.sh | bash`,
    powershell: `irm ${base}/install/agent.ps1 | iex`,
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(commands[os]);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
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
              A small local app for the computer that holds your POS database.
              It answers questions about your data in{" "}
              <b>English, Urdu, or Roman Urdu</b>, reads your database{" "}
              <b>read-only</b>, and nothing is uploaded anywhere.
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

        <main className="agi-grid">
          {/* ---- Left: one-line install + offline fallback ---- */}
          <div className="agi-col">
            <article className="agi-card">
              <div className="agi-stephead">
                <div className="agi-steptitle">
                  <span className="agi-num">1</span>
                  <h2>One-line install</h2>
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
              </div>

              <div className="agi-term">
                <code>
                  <span className="agi-prompt">{os === "bash" ? "$ " : "PS> "}</span>
                  {commands[os]}
                </code>
                <button type="button" className="agi-copybtn" onClick={copy}>
                  {copied ? (
                    <I size={16}><path d="M5 13l4 4L19 7" /></I>
                  ) : (
                    <I size={16}>
                      <rect x="9" y="9" width="11" height="11" rx="2" />
                      <path d="M5 15V5a2 2 0 0 1 2-2h10" />
                    </I>
                  )}
                  {copied ? "Copied!" : "Copy command"}
                </button>
              </div>

              <div className="agi-flow">
                <div>
                  <h3>
                    <I size={16}>
                      <rect x="3" y="4" width="18" height="16" rx="2" />
                      <path d="M7 9l3 3-3 3" />
                    </I>
                    Run on the shop computer
                  </h3>
                  <p>
                    Paste in {os === "bash" ? "Terminal" : "PowerShell"} — the
                    platform address is already filled in.
                  </p>
                </div>
                <div>
                  <h3>
                    <I size={16}>
                      <circle cx="9" cy="8" r="3.5" />
                      <path d="M3 20c0-3.3 2.7-6 6-6" />
                      <path d="M15 16l2 2 4-4" />
                    </I>
                    Enter your agent sign-in
                  </h3>
                  <p>
                    The username and password you created on the{" "}
                    <Link to="/agent/signup">signup page</Link>.
                  </p>
                </div>
                <div>
                  <h3>
                    <I size={16}>
                      <rect x="3" y="4" width="18" height="16" rx="2" />
                      <path d="M3 9h18M10 13l-2 2 2 2" />
                    </I>
                    Opens in your browser
                  </h3>
                  <p>
                    Installs, starts and opens{" "}
                    <code className="agi-chip">http://127.0.0.1:8765</code>.
                  </p>
                </div>
              </div>
            </article>
            <article className="agi-card agi-card--tint agi-card--row agi-offline">
              <div>
                <div className="agi-steptitle">
                  <span className="agi-num agi-num--alt">3</span>
                  <h2>Without internet on the shop computer</h2>
                </div>
                <p>
                  Sign up on any connected device and press{" "}
                  <b>Download the agent ZIP</b> on the success screen, copy it
                  over (USB), then run <code className="agi-chip">bash run.sh</code>{" "}
                  or <code className="agi-chip">run.bat</code> inside the folder.
                </p>
              </div>
              <Link to="/agent/signup" className="agi-btnline">
                <I size={16}>
                  <path d="M12 4v10M7 11l5 5 5-5M5 20h14" />
                </I>
                Get the offline ZIP
              </Link>
            </article>
          </div>
          <aside className="agi-col">
            <article className="agi-card">
              <div className="agi-cardhead">
                <span className="agi-num">2</span>
                <h2>What the installer does</h2>
              </div>
              <ul className="agi-list">
                <li>
                  <span className="agi-ico">
                    <I size={17}>
                      <path d="M12 3l7 3v5c0 5-3.5 8.5-7 10-3.5-1.5-7-5-7-10V6l7-3z" />
                      <path d="M9 12l2 2 4-4" />
                    </I>
                  </span>
                  <div>
                    <h3>Python 3.9+ check</h3>
                    <p>
                      Checks for <b>Python 3.9+</b> and tells you exactly how to
                      get it if it is missing.
                    </p>
                  </div>
                </li>
                <li>
                  <span className="agi-ico">
                    <I size={17}>
                      <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z" />
                    </I>
                  </span>
                  <div>
                    <h3>Private isolated environment</h3>
                    <p>
                      Downloads the agent into{" "}
                      <code className="agi-chip">~/.universapos-agent</code> and
                      builds a private Python environment there. Nothing is
                      installed system-wide.
                    </p>
                  </div>
                </li>
                <li>
                  <span className="agi-ico">
                    <I size={17}>
                      <circle cx="8" cy="15" r="4" />
                      <path d="M11 12L20 3M16 7l3 3M13 10l2 2" />
                    </I>
                  </span>
                  <div>
                    <h3>User-only credentials</h3>
                    <p>
                      Saves your sign-in to{" "}
                      <code className="agi-chip">~/.pos_agent/config.json</code>{" "}
                      (Windows:{" "}
                      <code className="agi-chip">
                        %USERPROFILE%\.pos_agent\config.json
                      </code>
                      ) with permissions only your user can read.
                    </p>
                  </div>
                </li>
                <li>
                  <span className="agi-ico">
                    <I size={17}>
                      <rect x="9" y="3" width="6" height="6" rx="1" />
                      <rect x="3" y="15" width="6" height="6" rx="1" />
                      <rect x="15" y="15" width="6" height="6" rx="1" />
                      <path d="M12 9v3M6 15v-3h12v3" />
                    </I>
                  </span>
                  <div>
                    <h3>Localhost-only listener</h3>
                    <p>
                      Starts the agent on{" "}
                      <code className="agi-chip">http://127.0.0.1:8765</code> and
                      opens it. It only listens on this computer; nobody else on
                      the network can reach it.
                    </p>
                  </div>
                </li>
                <li>
                  <span className="agi-ico">
                    <I size={17}>
                      <path d="M21 12a9 9 0 1 1-3-6.7" />
                      <path d="M21 4v5h-5" />
                    </I>
                  </span>
                  <div>
                    <h3>Updating &amp; fixes</h3>
                    <p>
                      Run the same command again to update in place. Port 8765
                      busy? Start with <code className="agi-chip">AGENT_PORT=8766</code>.
                      Logs live in <code className="agi-chip">agent.log</code>{" "}
                      inside the install folder; uninstall by deleting{" "}
                      <code className="agi-chip">~/.universapos-agent</code> and{" "}
                      <code className="agi-chip">~/.pos_agent</code>.
                    </p>
                  </div>
                </li>
              </ul>
            </article>
          </aside>
        </main>

        <footer className="agi-foot">
          <span>
            Platform administrators see this account under{" "}
            <b>Admin → AI Agents</b> and can switch it off there.
          </span>
          <Link to="/agent/signup">Create an AI Agent account</Link>
          <Link to="/">Back to home</Link>
        </footer>
      </div>
    </div>
  );
}

export default function AgentInstallPage() {
  return (<div className="site"><SiteHeader /><div style={{ paddingTop: 72 }}><AgentInstallPageBody /></div><SiteFooter /></div>);
}
