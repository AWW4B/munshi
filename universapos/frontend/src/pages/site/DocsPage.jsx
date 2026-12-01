import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { SitePage, Shot } from "../../components/site/SiteParts";
import { DOES } from "../../data/features";
// Written by tools/release.py from the same map of the app the assistant uses.
import site from "../../data/site.json";

const ROLES = [["", "Everyone"], ["cashier", "A cashier"], ["manager", "A manager"], ["owner", "An owner"]];
const allowed = (who, role) => !role || who === "everyone" || (who === "owner and manager" && role !== "cashier") || (who === "owner only" && role === "owner");
const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);
// jobs in the order they happen: make a sale before discounts, adding before correcting
const rank = (title) => (/^Make a sale/.test(title) ? 0 : /^(Add|Record|Open|Receive|Take|Make)/.test(title) ? 1 : 2);
const SAY = [
  ["Bilal ka udhaar kitna hai?", "Opens Customers and tells you the balance."],
  ["Add expense 500 for tea", "Fills in the expense and waits for your Confirm."],
  ["Aaj ki sale batao", "Adds up today's bills."],
  ["Show me what is running out", "Lists the low and out items."],
];
const WHEN = new Date(site.date).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });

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
  const latest = site.history[0];

  return (
    <SitePage wide>
      <h1>Docs</h1>
      <div className="docs">
        <aside className="docs__side" aria-label="Find and filter">
          <div className="field"><label htmlFor="docs-search">Search</label>
            <input id="docs-search" type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="For example: udhaar" /></div>
          <div className="field"><label htmlFor="docs-role">I am</label>
            <select id="docs-role" value={role} onChange={(e) => setRole(e.target.value)}>
              {ROLES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select></div>
          <nav aria-label="Sections">
            <a href="#new">New in {site.version}</a>
            <a href="#start">Get started</a>
            <a href="#voice">Use your voice</a>
            <a href="#features">What it does</a>
            <h4>Every screen</h4>
            {guide.map((area) => <a key={area.area} href={`#${area.area}`}>{area.area}</a>)}
          </nav>
        </aside>
        <div>
          {!words && (
            <>
              <section id="new" className="docs__block">
                <h2>New in {site.version} <span className="tag">{WHEN}</span></h2>
                <ul className="docs__new">{latest.notes.map((n) => <li key={n}>{n}</li>)}</ul>
              </section>

              <section id="start" className="docs__block">
                <h2>Get started</h2>
                <ol>
                  <li><Link to="/download">Download</Link> and install the app, then create your shop in it.</li>
                  <li>Sign in with your owner username and password. This works without internet.</li>
                  <li>Press Ask your assistant at the bottom of any screen, or Help at the top for tips.</li>
                  <li>Want your phone too? In the app, open Settings, Connections, Phones, and pair it with a code.</li>
                </ol>
              </section>

              <section id="voice" className="docs__block">
                <h2>Use your voice</h2>
                <p>Press the microphone at the bottom of any screen and say what you need, in Roman Urdu or English. The assistant opens the right screen and does the typing. Nothing is saved until you press Confirm.</p>
                <dl className="docs__say">
                  {SAY.map(([say, does]) => <div key={say}><dt>“{say}”</dt><dd>{does}</dd></div>)}
                </dl>
              </section>

              <section id="features" className="docs__block">
                <h2>What it does</h2>
                {DOES.map((d) => (
                  <article key={d.id} className="docs__feature">
                    <div>
                      <h3>{d.name}</h3>
                      <ul>{d.lines.map((l) => <li key={l}>{l}</li>)}</ul>
                    </div>
                    <Shot name={d.pic} alt={d.alt} />
                  </article>
                ))}
              </section>
            </>
          )}
          {guide.length === 0 && <p>Nothing matches. Try other words.</p>}
          {guide.map((area) => (
            <section key={area.area} id={area.area} className="docs__block">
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
    </SitePage>
  );
}
