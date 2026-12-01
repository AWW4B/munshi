import { Link } from "react-router-dom";
import { SiteShell } from "./SiteShell";
// Written by tools/release.py: version, sizes, checksums and history.
import site from "../../data/site.json";

// Always the newest release of the public downloads repository; older files are not kept.
const FILES = "https://github.com/AWW4B/universal-pos-downloads/releases/latest/download/";

export default function DownloadPage() {
  return (
    <SiteShell title="Download Universal POS System">
      <p className="lp-body">Latest version {site.version}{site.date ? `, released ${site.date}` : ""}.</p>
      <h2>Windows computer</h2>
      <p className="lp-body">The desktop app. Your shop lives here.</p>
      <p>
        <a className="lp-btn lp-btn--rose lp-btn--lg" href={`${FILES}UniversalPOS-setup.exe`}>
          Download for Windows
        </a>
      </p>
      <p className="lp-body">Needs Windows 10 (version 1809 or later) or Windows 11, 64-bit.</p>
      <Checksum name="UniversalPOS-setup.exe" />
      <ol>
        <li>Run the downloaded file. Windows may warn about an unknown publisher.</li>
        <li>Open Universal POS System and create your shop there. No website account is needed.</li>
        <li>For the AI assistant, open it in the app and press Request access.</li>
        <li>Updating? Run the newer installer. Your shop's data stays on the computer.</li>
      </ol>

      <h2>Android phone</h2>
      <p>
        <a className="lp-btn lp-btn--navy lp-btn--lg" href={`${FILES}UniversalPOS.apk`}>
          Download for Android
        </a>
      </p>
      <p className="lp-body">Needs Android 7 or newer. This is a test version.</p>
      <Checksum name="UniversalPOS.apk" />
      <ol>
        <li>Open the downloaded file on the phone and allow installing it when Android asks.</li>
        <li>On the computer open Manage, then Phones, choose a user and press Show pairing code.</li>
        <li>In the phone app press Scan the code on the computer. Keep the computer on.</li>
      </ol>

      <p className="lp-body">
        Using another POS already? The <Link to="/agent/install">AI Agent</Link> installs separately.
      </p>

      <h2>Version history</h2>
      <p className="lp-body">Only the latest version can be downloaded.</p>
      {site.history.map((entry, i) => (
        <details key={entry.version} open={i === 0}>
          <summary>{entry.version} · {entry.date}</summary>
          <ul>{entry.notes.map((note) => <li key={note}>{note}</li>)}</ul>
        </details>
      ))}
    </SiteShell>
  );
}

function Checksum({ name }) {
  const file = site.files[name];
  if (!file) return null;
  return <p className="lp-body checksum">{file.mb} MB · SHA-256 <code>{file.sha256}</code></p>;
}
