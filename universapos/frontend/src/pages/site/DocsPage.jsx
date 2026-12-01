import { SiteShell } from "./SiteShell";
// Written by tools/release.py from the same map of the app the assistant uses.
import site from "../../data/site.json";

export default function DocsPage() {
  return (
    <SiteShell title="Docs">
      <p className="lp-body">Version {site.version}. Every screen of the desktop app, and how to do each job on it.</p>
      <nav aria-label="Areas" className="doc-areas">
        {site.guide.map((area) => <a key={area.area} href={`#${area.area}`}>{area.area}</a>)}
      </nav>
      <h2>Get started</h2>
      <ol>
        <li>Download and install the app, then create your shop in it. The setup guide takes you through the rest.</li>
        <li>Sign in with your owner username and password. This works without internet.</li>
        <li>Press Help at the top of any screen for its tips.</li>
      </ol>
      {site.guide.map((area) => (
        <section key={area.area} id={area.area}>
          <h2>{area.area}</h2>
          {area.screens.map((screen) => (
            <div key={screen.screen}>
              <h3>{screen.screen}</h3>
              <p className="lp-body">{screen.what}. <em>For {screen.who}.</em></p>
              {screen.tasks.map((task) => (
                <details key={task.title}>
                  <summary>{task.title}</summary>
                  <ol>{task.steps.map((step) => <li key={step}>{step}</li>)}</ol>
                </details>
              ))}
            </div>
          ))}
        </section>
      ))}
    </SiteShell>
  );
}
