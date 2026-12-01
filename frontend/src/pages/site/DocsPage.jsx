import { useMemo, useState } from "react";
import { SiteShell } from "./SiteShell";
// Written by tools/release.py from the same map of the app the assistant uses.
import site from "../../data/site.json";

const ROLES = [["", "Everyone"], ["cashier", "A cashier"], ["manager", "A manager"], ["owner", "An owner"]];
const allowed = (who, role) => !role || who === "everyone" || (who === "owner and manager" && role !== "cashier") || (who === "owner only" && role === "owner");
const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);
// jobs in the order they happen: make a sale before discounts, adding before correcting
const rank = (title) => (/^Make a sale/.test(title) ? 0 : /^(Add|Record|Open|Receive|Take|Make)/.test(title) ? 1 : 2);

export default function DocsPage() {
  const [role, setRole] = useState("");
  const [query, setQuery] = useState("");
  const words = query.trim().toLowerCase();
  const guide = useMemo(() => site.guide.map((area) => ({
    ...area,
    screens: area.screens.filter((s) => allowed(s.who, role)).map((s) => ({
      ...s,
      tasks: [...s.tasks].sort((a, b) => rank(a.title) - rank(b.title)).filter((t) =>
        !words || `${s.screen} ${s.what} ${t.title} ${t.steps.join(" ")}`.toLowerCase().includes(words)),
    })).filter((s) => !words || s.tasks.length || `${s.screen} ${s.what}`.toLowerCase().includes(words)),
  })).filter((area) => area.screens.length), [role, words]);

  return (
    <SiteShell title="Docs" wide>
      <p>Version {site.version}. Every screen of the desktop app, and how to do each job on it.</p>
      <div className="docs" style={{ marginTop: 32 }}>
        <aside className="docs__side" aria-label="Find and filter">
          <div className="field"><label htmlFor="docs-search">Search the docs</label>
            <input id="docs-search" type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="For example: udhaar" /></div>
          <div className="field"><label htmlFor="docs-role">I am</label>
            <select id="docs-role" value={role} onChange={(e) => setRole(e.target.value)}>
              {ROLES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select></div>
          <nav aria-label="Areas">
            <h4>Menu</h4>
            {guide.map((area) => <a key={area.area} href={`#${area.area}`}>{area.area}</a>)}
          </nav>
        </aside>
        <div>
          <section>
            <h2 style={{ marginTop: 0 }}>Get started</h2>
            <ol>
              <li>Download and install the app, then create your shop in it. The setup guide takes you through the rest.</li>
              <li>Sign in with your owner username and password. This works without internet.</li>
              <li>Press Help at the top of any screen for its tips, or press Ask your assistant at the bottom.</li>
            </ol>
          </section>
          {guide.length === 0 && <p>Nothing matches. Try other words.</p>}
          {guide.map((area) => (
            <section key={area.area} id={area.area}>
              <h2>{area.area}</h2>
              {area.screens.map((screen) => (
                <div key={screen.screen}>
                  <h3>{screen.screen}</h3>
                  <p>{capital(screen.what)}. <em>For {screen.who}.</em></p>
                  {screen.tasks.map((task) => (
                    <div className="docs__task" key={task.title}>
                      <details open={Boolean(words)}>
                        <summary>{task.title}</summary>
                        <ol>{task.steps.map((step) => <li key={step}>{step}</li>)}</ol>
                      </details>
                    </div>
                  ))}
                </div>
              ))}
            </section>
          ))}
        </div>
      </div>
    </SiteShell>
  );
}
