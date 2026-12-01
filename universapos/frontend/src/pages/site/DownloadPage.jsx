import { useState } from "react";
import { Link } from "react-router-dom";
import { SiteShell } from "./SiteShell";
// Written by tools/release.py: version, sizes, checksums and history.
import site from "../../data/site.json";

// Always the newest release of the public downloads repository; older files are not kept.
const FILES = "https://github.com/AWW4B/universal-pos-downloads/releases/latest/download/";
const onPhone = () => /Android/i.test(navigator.userAgent);

/** Which file, and how to install it: the visitor's own device first. */
export default function DownloadPage() {
  const [phoneFirst] = useState(onPhone);
  const windows = (
    <section key="win" className={`dl__main${phoneFirst ? " dl__main--second" : ""}`} aria-label="Windows computer">
      <h2 style={{ margin: 0 }}>Windows computer</h2>
      <p>The desktop app. Your shop lives here, and it works without internet. Needs Windows 10 (version 1809 or later) or Windows 11, 64-bit.</p>
      <a className={`s-btn s-btn--big${phoneFirst ? " s-btn--second" : ""}`} href={`${FILES}UniversalPOS-setup.exe`}>Download for Windows</a>
      <Check name="UniversalPOS-setup.exe" />
      <ol>
        <li>Run the downloaded file.</li>
        <li>If Windows says "Windows protected your PC", press <strong>More info</strong>, then <strong>Run anyway</strong>. The installer is not signed yet.</li>
        <li>Open Universal POS System and create your shop there. No website account is needed.</li>
        <li>For the assistant, open it in the app and press Request access.</li>
        <li>Updating? Run the newer installer. Your shop's data stays on the computer.</li>
      </ol>
    </section>
  );
  const android = (
    <section key="and" className={`dl__main${phoneFirst ? "" : " dl__main--second"}`} aria-label="Android phone">
      <h2 style={{ margin: 0 }}>Android phone <span className="tag">Test version</span></h2>
      <p>Today's figures and the assistant on your phone. Needs Android 7 or newer, and your shop computer must be on.</p>
      <a className={`s-btn s-btn--big${phoneFirst ? "" : " s-btn--second"}`} href={`${FILES}UniversalPOS.apk`}>Download for Android</a>
      <Check name="UniversalPOS.apk" />
      <ol>
        <li>Open the downloaded file on the phone and allow installing it when Android asks.</li>
        <li>On the computer open Settings, then Phones, choose who will use the phone and press Show pairing code.</li>
        <li>In the phone app press Scan the code on the computer.</li>
      </ol>
    </section>
  );
  const [latest, ...older] = site.history;
  return (
    <SiteShell title="Download">
      <p>Version {site.version}{site.date ? `, released ${site.date}` : ""}. Using another POS already? The <Link to="/agent/install">AI Agent</Link> installs separately.</p>
      <div className="dl">{phoneFirst ? [android, windows] : [windows, android]}</div>

      <h2>What is new</h2>
      <ul>{latest.notes.slice(0, 3).map((note) => <li key={note}>{note}</li>)}</ul>
      <details>
        <summary>All changes</summary>
        <h3>{latest.version} · {latest.date}</h3>
        <ul>{latest.notes.map((note) => <li key={note}>{note}</li>)}</ul>
        {older.map((entry) => (
          <div key={entry.version}>
            <h3>{entry.version} · {entry.date}</h3>
            <ul>{entry.notes.map((note) => <li key={note}>{note}</li>)}</ul>
          </div>
        ))}
      </details>
      <p style={{ marginTop: 16 }}>Only the latest version can be downloaded.</p>
    </SiteShell>
  );
}

function Check({ name }) {
  const file = site.files[name];
  if (!file) return null;
  return (
    <details style={{ width: "100%" }}>
      <summary>Check the file ({file.mb} MB)</summary>
      <p>SHA-256: <code>{file.sha256}</code></p>
    </details>
  );
}
