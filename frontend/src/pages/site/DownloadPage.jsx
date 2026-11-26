import { Link } from "react-router-dom";
import { SiteShell } from "./SiteShell";

export default function DownloadPage() {
  return (
    <SiteShell title="Download Universal POS System">
      <p className="lp-body">The desktop app for Windows. Your shop lives here.</p>
      {/* __INSTALLER__: set by vite.config.js when the installer file exists. */}
      {__INSTALLER__ ? (
        <p>
          <a className="lp-btn lp-btn--rose lp-btn--lg" href="/downloads/UniversaPOS-setup.exe" download>
            Download for Windows
          </a>
        </p>
      ) : (
        <p className="lp-body" role="status"><strong>The installer is not published yet.</strong></p>
      )}
      <ol>
        <li>Run the downloaded file. Windows may warn about an unknown publisher.</li>
        <li><Link to="/signup">Create your shop</Link> if you do not have one.</li>
        <li>Open Universal POS System and sign in with that username and password.</li>
      </ol>
      <p className="lp-body">
        Using another POS already? The <Link to="/agent/install">AI Agent</Link> installs separately.
      </p>
    </SiteShell>
  );
}
