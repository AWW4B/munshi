import { Link } from "react-router-dom";
import { SiteShell } from "./SiteShell";

// Set at build time: VITE_SUPPORT_EMAIL=... npm run build
const EMAIL = import.meta.env.VITE_SUPPORT_EMAIL;

export default function SupportPage() {
  return (
    <SiteShell title="Support">
      <h2>Common problems</h2>
      <dl>
        <dt>“Cannot reach the server”</dt>
        <dd>Check your internet connection, then close and reopen the app.</dd>
        <dt>“Too many failed sign-ins”</dt>
        <dd>Wait for the time shown, then try again.</dd>
        <dt>“This is an AI-only Agent account”</dt>
        <dd>Those accounts sign in inside the AI Agent app, not the POS app.</dd>
        <dt>I need a backup restored</dt>
        <dd>The owner creates and restores backups in the app, under Manage, Backup &amp; data. One is also made each day the app starts.</dd>
      </dl>
      <p className="lp-body">Step-by-step help is in the <Link to="/guides">docs</Link>.</p>
      <h2>Contact us</h2>
      {EMAIL ? (
        <p className="lp-body">Email <a href={`mailto:${EMAIL}`}>{EMAIL}</a>.</p>
      ) : (
        <p className="lp-body">Contact details have not been published yet.</p>
      )}
    </SiteShell>
  );
}
