import { Link } from "react-router-dom";
import { SiteShell } from "./SiteShell";

// The newest release of the public downloads repository: nothing here changes for a new version.
const FILES = "https://github.com/AWW4B/universal-pos-downloads/releases/latest/download/";

export default function DownloadPage() {
  return (
    <SiteShell title="Download Universal POS System">
      <h2>Windows computer</h2>
      <p className="lp-body">The desktop app. Your shop lives here.</p>
      <p>
        <a className="lp-btn lp-btn--rose lp-btn--lg" href={`${FILES}UniversalPOS-setup.exe`}>
          Download for Windows
        </a>
      </p>
      <p className="lp-body">Needs Windows 10 (version 1809 or later) or Windows 11, 64-bit.</p>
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
      <ol>
        <li>Open the downloaded file on the phone and allow installing it when Android asks.</li>
        <li>On the computer open Manage, then Phones, choose a user and press Show pairing code.</li>
        <li>In the phone app press Scan the code on the computer. Keep the computer on.</li>
      </ol>

      <p className="lp-body">
        Using another POS already? The <Link to="/agent/install">AI Agent</Link> installs separately.
      </p>
    </SiteShell>
  );
}
