import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { HeroVideo, Shot, SiteFooter, SiteHeader, useScrollEffects, usePrefetch } from "../components/site/SiteParts";
import { VoiceDemo } from "../components/site/VoiceDemo";
import media from "../data/media.json";
import { DOES } from "../data/features";

const SAFE = [
  ["On your computer", "Your records, backups and pictures stay on the shop computer."],
  ["Backed up", "A copy is made each day the app starts."],
  ["Roles that fit a shop", "Owner, manager and cashier each see only what they need."],
  ["A history of changes", "Who changed what, and when. It cannot be edited."],
];
const PLANS = [
  ["One shop", "The Windows app for your shop computer, with the phone app and the web dashboard.", "Every sale, stock, udhaar and cash feature, working without internet."],
  ["With the assistant", "Ask in Roman Urdu or English, and let it do the work after you confirm.", "Used through your business and billed by how much it is used."],
  ["More shops", "Run several shops under one owner, sharing one assistant approval.", "Each shop keeps its own records."],
];
const STEPS = [
  { name: "On the shop computer", text: "Sell, stock, buying and cash. It all lives here, and works without internet." },
  { name: "In your pocket", text: "Today's figures and the assistant on your Android phone." },
  { name: "On the web", text: "Check your shop from anywhere. Read only, and private to you." },
];

export default function HomePage() {
  const { hash } = useLocation();
  const [current, setCurrent] = useState(DOES[0].id);
  const sections = useRef({});
  usePrefetch([...DOES.map((d) => media[d.pic].src), media.phone.src]);
  useScrollEffects();

  useEffect(() => {
    if (!hash) return;
    const target = document.getElementById(hash.slice(1));
    if (target) requestAnimationFrame(() => target.scrollIntoView({ block: "start" }));
  }, [hash]);

  // the list on the left follows the part being read
  useEffect(() => {
    if (!("IntersectionObserver" in window)) return undefined;
    const watch = new IntersectionObserver((entries) => {
      const seen = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
      if (seen) setCurrent(seen.target.dataset.part);
    }, { rootMargin: "-30% 0px -55% 0px" });
    Object.values(sections.current).forEach((el) => el && watch.observe(el));
    return () => watch.disconnect();
  }, []);

  return (
    <div className="site">
      <SiteHeader overHero />

      <section className="hero" data-hero data-tone="light">
        <div className="hero__wave" aria-hidden="true" />
        <div className="wrap hero__grid">
          <div className="rise">
            <h1 className="two-tone">The POS system for everyone.<span>Sell, stock, udhaar and cash. Or just ask.</span></h1>
            <div className="hero__actions">
              <Link to="/download" className="s-btn s-btn--big">Download for Windows</Link>
            </div>
          </div>
          <div className="rise" style={{ "--d": "120ms" }}>
            <HeroVideo alt="A shopkeeper types Sella Rice ka stock 500 add kardo to the assistant; it asks to confirm, then opens Stock and adds 500 by itself" />
          </div>
        </div>
      </section>

      <section id="assistant" className="scene scene--dark" data-reveal data-tone="dark">
        <div className="wrap asks">
          <div className="rise">
            <h2 className="h2">Say it. <span>It's done.</span></h2>
            <p className="asks__lead">Run the whole shop with your voice. You don't need to know where anything is.</p>
          </div>
          <div className="rise" style={{ "--d": "120ms" }}><VoiceDemo /></div>
        </div>
      </section>

      <section id="features" className="band" data-tone="light">
        <div className="wrap does">
          <ul className="does__list" aria-label="What it does">
            {DOES.map((d) => <li key={d.id}><a href={`#${d.id}`} aria-current={current === d.id}>{d.name}</a></li>)}
          </ul>
          <div>
            {DOES.map((d) => (
              <article key={d.id} id={d.id} className="does__item rise" data-part={d.id} ref={(el) => { sections.current[d.id] = el; }}>
                <h2 className="h2">{d.head[0]} <span>{d.head[1]}</span></h2>
                <ul className="does__lines">{d.lines.map((l) => <li key={l}>{l}</li>)}</ul>
                <Shot name={d.pic} alt={d.alt} />
              </article>
            ))}
          </div>
        </div>
      </section>

      <section id="pocket" className="pin" data-pin={STEPS.length} data-step="0" data-reveal data-tone="dark">
        <div className="pin__stage">
          <div className="wrap pin__grid">
            <div className="pin__text">
              <h2 className="h2">Everywhere <span>you are.</span></h2>
              <ol className="pin__steps">
                {STEPS.map((s, i) => (
                  <li key={s.name} data-i={i}><h3>{s.name}</h3><p>{s.text}</p></li>
                ))}
              </ol>
              <div className="pin__links">
                <Link to="/download" className="s-link">Get the phone app</Link>
                <Link to="/signin" className="s-link">Open the web dashboard</Link>
              </div>
            </div>
            <div className="pin__visual">
              <figure className="pin__desk" data-i="0">
                <div className="frame"><i /><i /><i /></div>
                <img src={media.home.src} width={media.home.w} height={media.home.h} alt="The app on the shop computer: today's sales and what needs you" loading="lazy" decoding="async" />
              </figure>
              <figure className="pin__phone" data-i="1">
                <img src={media.phone.src} width={media.phone.w} height={media.phone.h} alt="The phone's Today screen: sales, money, what needs you, and the assistant" loading="lazy" decoding="async" />
              </figure>
              <figure className="pin__web" data-i="2">
                <div className="frame"><i /><i /><i /><b>tezkhata.duckdns.org</b></div>
                <img src={media.reports.src} width={media.reports.w} height={media.reports.h} alt="Reports in a web browser" loading="lazy" decoding="async" />
              </figure>
            </div>
          </div>
        </div>
      </section>

      <section className="band" data-tone="light">
        <div className="wrap">
          <h2 className="h2 rise">Your records are safe. <span>They stay on your computer.</span></h2>
          <div className="facts">
            {SAFE.map(([title, text], i) => (
              <div key={title} className="rise" style={{ "--d": `${i * 80}ms` }}><h3>{title}</h3><p className="quiet">{text}</p></div>
            ))}
          </div>
        </div>
      </section>

      <section className="band band--slim band--tint" data-tone="light">
        <div className="wrap">
          <p><strong>Already using another POS?</strong> <span className="quiet">The AI Agent reads your database, read only, in English or Urdu.</span></p>
          <Link to="/agent/install" className="s-link">Learn about the AI Agent</Link>
        </div>
      </section>

      <section id="pricing" className="band" data-tone="light">
        <div className="wrap">
          <h2 className="h2 rise">Plans. <span>Ask us for the price that fits your shop.</span></h2>
          <div className="trio">
            {PLANS.map(([name, text, extra], i) => (
              <div className="card card--plain rise" style={{ "--d": `${i * 90}ms` }} key={name}>
                <h3>{name}</h3>
                <p className="grow">{text}</p>
                <p className="quiet">{extra}</p>
                <Link to="/support#contact" className="s-link">Ask us</Link>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="scene scene--end" data-reveal data-tone="dark">
        <div className="wrap" style={{ textAlign: "center" }}>
          <h2 className="h2 rise">Start with the Windows app.</h2>
          <div className="rise" style={{ marginTop: 28, "--d": "100ms" }}><Link to="/download" className="s-btn s-btn--big">Download for Windows</Link></div>
        </div>
      </section>

      <SiteFooter />
    </div>
  );
}
