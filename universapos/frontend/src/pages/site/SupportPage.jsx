import { Link } from "react-router-dom";
import { SiteShell } from "./SiteShell";

// Set at build time: VITE_SUPPORT_EMAIL=... npm run build
const EMAIL = import.meta.env.VITE_SUPPORT_EMAIL;

const PROBLEMS = [
  ["I cannot reach the server", ["Check this computer's internet connection.", "Close the app and open it again."], "/guides#Home"],
  ["It says too many failed sign-ins", ["Wait for the time shown.", "Try again with the right password.", "Forgot it? The Business Owner uses Forgot password and the recovery code."], "/guides#Home"],
  ["It says this is an AI-only Agent account", ["AI Agent accounts sign in inside the AI Agent app, not the shop app.", "Open the AI Agent on the computer that holds your database."], "/agent/install"],
  ["I need a backup restored", ["Open Settings, then Backup & data.", "Press More beside the copy you want and choose Restore.", "A safety copy of today is made first. Restart the app afterwards."], "/guides#Settings"],
];

export default function SupportPage() {
  return (
    <SiteShell title="Support">
      <p>The four problems people meet most, with the steps that fix them.</p>
      {PROBLEMS.map(([title, steps, link]) => (
        <section key={title}>
          <h2>{title}</h2>
          <ol>{steps.map((s) => <li key={s}>{s}</li>)}</ol>
          <Link to={link} className="s-link">More in the docs</Link>
        </section>
      ))}
      <h2 id="contact">Contact us</h2>
      {EMAIL ? (
        <p>Email <a href={`mailto:${EMAIL}`}>{EMAIL}</a>.</p>
      ) : (
        <p>Our contact details have not been published yet. Until then, the <Link to="/guides">docs</Link> cover every screen and job.</p>
      )}
    </SiteShell>
  );
}
