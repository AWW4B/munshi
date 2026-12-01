import { Link } from "react-router-dom";
import "../../styles/home.css";

/** Header and column shared by the Download, Docs and Support pages. */
export function SiteShell({ title, children }) {
  return (
    <div className="lp">
      <header className="lp-header">
        <Link to="/" className="lp-brand" aria-label="Universal POS System home">
          <span className="lp-brand__mark">U</span>
          <span>Universal <em>POS</em> System</span>
        </Link>
        <nav className="lp-nav" aria-label="Main">
          <Link to="/">Home</Link>
          <Link to="/download">Download</Link>
          <Link to="/guides">Docs</Link>
          <Link to="/support">Support</Link>
          <Link to="/signin">Sign in</Link>
        </nav>
        <div className="lp-header__actions">
          <Link to="/download" className="lp-btn lp-btn--navy lp-btn--sm">Get the app</Link>
        </div>
      </header>
      <main className="lp-section lp-doc">
        <h1 className="lp-h2">{title}</h1>
        {children}
      </main>
    </div>
  );
}
