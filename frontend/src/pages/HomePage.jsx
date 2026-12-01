import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { Clip, Shot, SiteFooter, SiteHeader, usePrefetch } from "../components/site/SiteParts";
import media from "../data/media.json";
import site from "../data/site.json";

// What the app does, in the order a day in the shop goes. Every line is something the app really does.
const DOES = [
  { id: "sell", name: "Sell", pic: "sell", alt: "New sale: products, the customer's discount on the bill, and a Charge button showing the amount",
    head: ["Sell in seconds.", "Scan, take cash, done."],
    lines: ["Scan a barcode or type a name.", "A customer's own discount applies by itself.", "Sell on udhaar and see who owes you."] },
  { id: "stock", name: "Stock", pic: "stock", alt: "Products with cost, price and stock; out and low items are marked",
    head: ["Know what you have.", "And what is running out."],
    lines: ["See cost, price and stock for every product.", "Out and low items are marked, and listed on Home.", "Every change to a count says why it happened."] },
  { id: "buying", name: "Buying", pic: "buying", alt: "Buying: orders waiting to arrive, and what was received and paid",
    head: ["Order, receive, pay.", "Stock moves only when goods arrive."],
    lines: ["Note what you asked a supplier for.", "Press Receive when it comes; only then does stock go up.", "What you owe each supplier is always in view."] },
  { id: "udhaar", name: "Customers and udhaar", pic: "customers", alt: "Customers, those who owe first, with Receive payment beside each",
    head: ["Your udhaar book,", "without the notebook."],
    lines: ["Who owes you comes first.", "Take payments, and send a reminder on WhatsApp.", "Bring in an old paper register from a photo."] },
  { id: "money", name: "Money and reports", pic: "reports", alt: "A report with this period set against the one before",
    head: ["Did you make money?", "See it in one place."],
    lines: ["The drawer tells you at once if cash is short.", "Profit shows every part of the sum.", "Each report is set against the period before."] },
  { id: "lists", name: "Your lists", pic: "lists", alt: "Your own lists, such as repairs",
    head: ["Keep anything else", "the shop needs."],
    lines: ["Repairs, deliveries, members: make your own list.", "Describe it in words and the assistant suggests the columns.", "Choose what staff may see and change."] },
];
const SAFE = [
  ["On your computer", "Your records, backups and pictures stay on the shop computer. The website only shows them."],
  ["Backed up", "A copy is made each day the app starts, and you can make one at any time."],
  ["Roles that fit a shop", "Business owner, shop owner, manager and cashier each see only what they need."],
  ["A history of changes", "A diary shows who changed what and when. It cannot be edited."],
];
const PLANS = [
  ["One shop", "The Windows app for your shop computer, with the phone app and the web dashboard.", "Every sale, stock, udhaar and cash feature, working without internet."],
  ["With the assistant", "Ask in Roman Urdu or English, and let it do the work after you confirm.", "Used through your business and billed by how much it is used."],
  ["More shops", "Run several shops under one owner, sharing one assistant approval.", "Each shop keeps its own records."],
];

export default function HomePage() {
  const { hash } = useLocation();
  const [current, setCurrent] = useState(DOES[0].id);
  const sections = useRef({});
  usePrefetch([media.clip.src, ...DOES.map((d) => media[d.pic].src), media.phone.src]);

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

  const exe = site.files["UniversalPOS-setup.exe"];
  return (
    <div className="site">
      <SiteHeader overHero />

      <section className="hero" data-hero data-tone="light">
        <div className="hero__wave" aria-hidden="true" />
        <div className="wrap hero__grid">
          <div>
            <h1 className="two-tone">Your shop's operating system.<span>Selling, stock, udhaar and cash, with an AI helper.</span></h1>
            <div className="hero__actions">
              <Link to="/download" className="s-btn s-btn--big">Download for Windows</Link>
              <a href="#features" className="s-link">See how it works</a>
            </div>
            <p className="hero__fine">Windows 10 or 11{exe ? ` · ${exe.mb} MB` : ""} · Works without internet</p>
          </div>
          <Shot media={media.home} alt="Home: today's sales against a usual day, drawer cash, who owes you, profit for 30 days and what needs you" eager />
        </div>
      </section>

      <section id="features" className="band" data-tone="light">
        <div className="wrap does">
          <ul className="does__list" aria-label="What it does">
            {DOES.map((d) => <li key={d.id}><a href={`#${d.id}`} aria-current={current === d.id}>{d.name}</a></li>)}
          </ul>
          <div>
            {DOES.map((d) => (
              <article key={d.id} id={d.id} className="does__item" data-part={d.id} ref={(el) => { sections.current[d.id] = el; }}>
                <h2 className="h2">{d.head[0]} <span>{d.head[1]}</span></h2>
                <ul className="does__lines">{d.lines.map((l) => <li key={l}>{l}</li>)}</ul>
                <Shot media={media[d.pic]} alt={d.alt} />
              </article>
            ))}
          </div>
        </div>
      </section>

      <section id="assistant" className="band band--dark" data-tone="dark">
        <div className="wrap asks">
          <div>
            <h2 className="h2">Ask your shop. <span className="quiet">In your own words.</span></h2>
            <p className="quiet" style={{ marginTop: 16, fontSize: 18 }}>
              Type or say what you need, in Roman Urdu or English. It shows you the way, or does the work once you press Confirm.
            </p>
            <ul className="asks__facts">
              <li>Answers come from your own records.</li>
              <li>Nothing changes until you confirm it.</li>
              <li>Common commands work without internet.</li>
            </ul>
          </div>
          <Clip clip={media.clip} still={media["clip-still"]}
            alt="The assistant takes 'add expense 500 for tea', asks for confirmation, then fills in and saves the expense" />
        </div>
      </section>

      <section className="band" data-tone="light">
        <div className="wrap">
          <h2 className="h2">In your pocket, <span>and on the web.</span></h2>
          <div className="trio">
            <div className="card">
              <h3>Phone app</h3>
              <p className="grow">Today's figures and the assistant, on your Android phone. Pair it once with a code from the computer. This is a test version.</p>
              <img className="phone-shot" src={media.phone.src} width={media.phone.w} height={media.phone.h} loading="lazy" decoding="async"
                alt="The phone's Today screen: sales, money, what needs you, and the assistant" />
              <Link to="/download" className="s-link">Get the phone app</Link>
            </div>
            <div className="card">
              <h3>Web dashboard</h3>
              <p className="grow">See today's figures from anywhere through a private link, read only. They travel encrypted, and the computer must be on.</p>
              <Link to="/owner" className="s-link">Open the owner dashboard</Link>
            </div>
            <div className="card">
              <h3>More shops</h3>
              <p className="grow">Join another shop to your business with a code. One approval covers the assistant for all of them.</p>
              <a href="#pricing" className="s-link">See the plans</a>
            </div>
          </div>
        </div>
      </section>

      <section className="band band--slim band--tint" data-tone="light">
        <div className="wrap">
          <p><strong>Already using another POS?</strong> <span className="quiet">The AI Agent reads your database, read only, and answers in English or Urdu.</span></p>
          <Link to="/agent/install" className="s-link">Learn about the AI Agent</Link>
        </div>
      </section>

      <section className="band" data-tone="light">
        <div className="wrap">
          <h2 className="h2">Your records are safe. <span>They stay on your computer.</span></h2>
          <div className="facts">
            {SAFE.map(([title, text]) => <div key={title}><h3>{title}</h3><p className="quiet">{text}</p></div>)}
          </div>
        </div>
      </section>

      <section id="pricing" className="band band--tint" data-tone="light">
        <div className="wrap">
          <h2 className="h2">Plans. <span>Ask us for the price that fits your shop.</span></h2>
          <div className="trio">
            {PLANS.map(([name, text, extra]) => (
              <div className="card card--plain" key={name}>
                <h3>{name}</h3>
                <p className="grow">{text}</p>
                <p className="quiet">{extra}</p>
                <Link to="/support#contact" className="s-link">Ask us</Link>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="band band--dark" data-tone="dark">
        <div className="wrap" style={{ textAlign: "center" }}>
          <h2 className="h2">Start with the Windows app.</h2>
          <p className="quiet" style={{ margin: "12px 0 28px", fontSize: 18 }}>Create your shop on your own computer. No website account is needed.</p>
          <Link to="/download" className="s-btn s-btn--big">Download for Windows</Link>
        </div>
      </section>

      <SiteFooter />
    </div>
  );
}
