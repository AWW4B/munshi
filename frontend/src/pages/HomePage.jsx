import { useState } from "react";
import { Link } from "react-router-dom";
import "../styles/home.css";

const FEATURE_LINKS = [
  { href: "#features", label: "Point of sale & receipts" },
  { href: "#inventory", label: "Live inventory" },
  { href: "#purchases", label: "Purchases & expenses" },
  { href: "#builder", label: "No-code Business Builder" },
  { href: "#ai", label: "AI assistant & voice" },
  { href: "#agent", label: "Standalone AI Agent (any database)" },
  { href: "#reports", label: "Reports & dashboards" },
  { href: "#multi", label: "Multi-shop platform" },
];

const PAINS = [
  {
    title: "Sales live in a paper register",
    body: "Totals are added by hand at closing time. By then the day is over, and nobody knows which item actually sold.",
    fact: "If yesterday's numbers are typed up tomorrow, you are steering the shop by the rear-view mirror.",
    need: "You need a live sales screen",
  },
  {
    title: "Stock is counted by memory",
    body: "Low-stock surprises, dead items and missing units only show up when a customer asks for something you should have.",
    fact: "A stock count in a notebook goes stale the moment the next sale is rung up.",
    need: "You need stock that updates itself",
  },
  {
    title: "The same sale is entered three times",
    body: "Once in the register, once in Excel, once on the receipt pad. Staff re-enter the same data, and the three copies never agree.",
    fact: "Every copy you retype is another place for yesterday's numbers to be wrong today.",
    need: "You need one place for every sale",
  },
];

const BEFORE = [
  "Sales written in a paper register — totals added by hand at closing",
  "Stock counted from memory; shortages discovered at the counter",
  "Purchase invoices and expense receipts live in separate drawers",
  "Month-end report built in Excel from scraps of paper",
  "Changing a receipt line or a price waits for “the computer guy”",
  "Staff share one login — or the owner's",
];

const AFTER = [
  "Every sale one tap — receipt printed, day's totals live as you sell",
  "Stock moves itself with each sale and purchase, low-stock flagged early",
  "Purchases, expenses and profit in one ledger, per shop",
  "Reports ready when you ask: by day, product, till, expense or customer",
  "Change forms, lists and receipt text yourself, in minutes",
  "A login per person, roles decide what they can see and change",
];

const PROMISES = [
  {
    title: "Isolated by shop",
    body: "Every row belongs to a business. A login can never see another shop's products, sales, customers or staff.",
  },
  {
    title: "Roles, not shared passwords",
    body: "Owner, manager and cashier get their own logins. The API checks the role - not just which menu button is hidden.",
  },
  {
    title: "Backups that come back",
    body: "A nightly backup, a manual one before a risky change, and restore from the console when you actually need it.",
  },
  {
    title: "An audit trail",
    body: "Structural changes and AI questions are logged with who did what, and when. Secrets are redacted before they are stored.",
  },
];

const AUDIENCES = [
  {
    key: "owner",
    label: "Shop owners",
    title: "Know the shop without standing in it.",
    body: "You cannot be at the counter and with the supplier in the same afternoon. The dashboard and the assistant tell you what sold, what is low and what is owed - in one sentence.",
    points: [
      "Ask in plain English, Urdu or Roman Urdu; get the number with the SQL behind it",
      "Day, week and month sales without rebuilding a spreadsheet",
      "Each shop you own counted separately, never mixed together",
      "Profit after purchases and expenses, not just turnover",
    ],
  },
  {
    key: "cashier",
    label: "Cashiers",
    title: "Sell faster. Argue less.",
    body: "One screen, clear totals, stock and prices already right. The queue keeps moving and the receipt leaves with the customer.",
    points: [
      "Search or scan, change quantity in one tap",
      "Print the receipt before the customer changes their mind",
      "Cash, card or split payment - the till total stays live",
      "No owner settings on the counter screen to trip over",
    ],
  },
  {
    key: "manager",
    label: "Managers",
    title: "Run the floor on today's numbers.",
    body: "The reports a manager needs are the ones the owner also trusts: sales, stock, suppliers and staff activity, all from the same ledger.",
    points: [
      "Low-stock list ready before the supplier call",
      "Day sales, returns and expenses at a glance",
      "Add products, customers and suppliers without asking the owner",
      "Every change is audit-logged with who did it and when",
    ],
  },
  {
    key: "wholesaler",
    label: "Wholesalers",
    title: "Bulk sales without bulk paperwork.",
    body: "Large quantities, credit customers and supplier bills follow the same flow as a corner shop - the assistant simply answers bigger questions.",
    points: [
      "Quantities and prices in whatever units you actually sell",
      "Customer attached to every invoice, balance visible next time",
      "Outstanding money per customer, not one total in a notebook",
      "Purchases and sales in one ledger for the margin picture",
    ],
  },
  {
    key: "accountant",
    label: "Accountants",
    title: "Numbers you can trace.",
    body: "Every sale, return, purchase and expense is a row in the ledger with a timestamp and a user - and the audit log records structural changes too.",
    points: [
      "Reports by day, product, expense category, stock and outstanding",
      "Audit log for who changed what, and when",
      "Recycle bin instead of silent deletes",
      "AI answers are read-only and show the query they used",
    ],
  },
];

const SAMPLE_QUESTIONS = [
  "aaj ki total sale kitni hai?",
  "Which items are low on stock?",
  "Who owes me money, and how much?",
  "What is my profit this month?",
];

export default function HomePage() {
  const [menuOpen, setMenuOpen] = useState(false);
  const [activeQuestion, setActiveQuestion] = useState(SAMPLE_QUESTIONS[0]);
  const [copied, setCopied] = useState(false);
  const [audience, setAudience] = useState("owner");

  const copyQuestion = async () => {
    try {
      await navigator.clipboard.writeText(activeQuestion);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="lp">
      <header className="lp-header">
        <Link to="/" className="lp-brand" aria-label="Universal POS System home">
          <span className="lp-brand__mark">U</span>
          <span>Universal <em>POS</em> System</span>
        </Link>

        <nav className="lp-nav" aria-label="Main">
          <a href="#top">Home</a>
          <div className="lp-drop">
            <button type="button" className="lp-drop__btn"
              aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)}>
              Features <span aria-hidden>&#9662;</span>
            </button>
            {menuOpen && (
              <ul className="lp-drop__list" role="list">
                {FEATURE_LINKS.map((f) => (
                  <li key={f.href}>
                    <a href={f.href} onClick={() => setMenuOpen(false)}>{f.label}</a>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <a href="#pricing">Pricing</a>
          <a href="#contact">Contact</a>
          <a href="#about">About</a>
          <Link to="/guides">Docs</Link>
          <Link to="/support">Support</Link>
        </nav>

        <div className="lp-header__actions">
          <Link to="/download" className="lp-btn lp-btn--ghost lp-btn--sm">Download</Link>
          <Link to="/signup" className="lp-btn lp-btn--navy lp-btn--sm">Try for free</Link>
          <a href="#ai" className="lp-btn lp-btn--rose lp-btn--sm">See the AI</a>
        </div>
      </header>

      <section className="lp-hero" id="top">
        <p className="lp-pill">
          <span aria-hidden>&#9889;</span>
          Multi-shop POS with an AI assistant on your own numbers
        </p>

        <h1>
          Your shop's <em className="lp-accent-rose">operating system</em><br />
          <span className="lp-accent-navy">Powered by AI</span>
        </h1>

        <p className="lp-lead">
          <strong>Stop losing time</strong> to paper registers, missed stock counts
          and scattered data. Universal POS System puts selling, inventory, purchases,
          expenses and reporting in <strong>one place to work</strong> — while an
          AI assistant answers your questions in <strong>English, Urdu or Roman Urdu</strong>,
          straight from your own shop's data, typed or spoken.
        </p>

        <div className="lp-cta-row">
          <Link to="/signup" className="lp-btn lp-btn--rose lp-btn--lg">
            Create your shop <span aria-hidden>&#8594;</span>
          </Link>
          <Link to="/download" className="lp-btn lp-btn--ghost lp-btn--lg">
            Download the app
          </Link>
        </div>

        <div className="lp-ask">
          <p className="lp-ask__hint">
            <span className="lp-ask__dot" aria-hidden />
            Ask your shop a question — then try it for real, free, in your own shop.
          </p>
          <div className="lp-ask__chips">
            {SAMPLE_QUESTIONS.map((q) => (
              <button key={q} type="button"
                className={`lp-chip${q === activeQuestion ? " lp-chip--on" : ""}`}
                onClick={() => setActiveQuestion(q)}>
                {q}
              </button>
            ))}
          </div>
          <div className="lp-ask__box">
            <span className="lp-ask__preview">&ldquo;{activeQuestion}&rdquo;</span>
            <button type="button" className="lp-btn lp-btn--ghost lp-btn--sm"
              onClick={copyQuestion}>
              {copied ? "Copied" : "Copy"}
            </button>
            <Link to="/signup" className="lp-btn lp-btn--rose lp-btn--sm">
              Ask it in your shop <span aria-hidden>&#8594;</span>
            </Link>
          </div>
        </div>

        <ul className="lp-checks lp-checks--row">
          <li>No credit card required</li>
          <li>Ready in minutes, not months</li>
          <li>Your own shop's data only</li>
        </ul>
      </section>

      <section className="lp-section lp-section--soft" id="why">
        <h2 className="lp-h2">
          Does <span className="lp-accent-rose">your business</span> recognise
          itself <span className="lp-accent-rose">here</span>?
        </h2>
        <p className="lp-sub">
          <strong>Manual</strong> work, <strong>disconnected</strong> staff and
          <strong>scattered</strong> data are slowing your business down every
          single day.
        </p>

        <div className="lp-cards">
          {PAINS.map((p) => (
            <article className="lp-card" key={p.title}>
              <h3>{p.title}</h3>
              <p>{p.body}</p>
              <div className="lp-fact">
                <span aria-hidden>&#9888;</span> {p.fact}
              </div>
              <p className="lp-need">
                <a href="#features">{p.need}</a>
                <span className="lp-muted"> See how we solve this &#8250;</span>
              </p>
            </article>
          ))}
        </div>
      </section>

      <section className="lp-section">
        <p className="lp-eyebrow lp-eyebrow--rose">
          Your competitors made this switch. You haven't. Yet.
        </p>
        <h2 className="lp-h2">
          Before Universal POS System vs. <span className="lp-accent-rose">After Universal POS System</span>
        </h2>
        <p className="lp-sub">
          The same shop. The same team. A completely different day.
        </p>

        <div className="lp-ba">
          <div className="lp-ba__col lp-ba__col--before">
            <h3>Before Universal POS System</h3>
            <ul>
              {BEFORE.map((item) => (
                <li key={item}><span aria-hidden>&#10007;</span>{item}</li>
              ))}
            </ul>
          </div>
          <div className="lp-ba__col lp-ba__col--after">
            <h3>After Universal POS System</h3>
            <ul>
              {AFTER.map((item) => (
                <li key={item}><span aria-hidden>&#10003;</span>{item}</li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      <section className="lp-challenge">
        <h2>
          While you're still totalling the day by hand, the shop down the road
          already knows <span className="lp-accent-rose">tomorrow's numbers</span> —
          because the system told them.
        </h2>
        <p>
          The difference isn't effort. It's the system — and the system is
          within reach.
        </p>
        <a href="#ai" className="lp-btn lp-btn--rose lp-btn--lg">
          See how the AI closes the gap <span aria-hidden>&#8594;</span>
        </a>
      </section>

      <section className="lp-section" id="about">
        <p className="lp-eyebrow lp-eyebrow--center">The Universal POS System transformation</p>
        <h2 className="lp-h2 lp-h2--wide">
          Imagine running <span className="lp-accent-navy-strong">your entire business</span>
          from <span className="lp-accent-rose">one screen.</span>
        </h2>
        <p className="lp-sub">
          No chasing updates, no re-entering data, no waiting for last month's
          report. Every sale, item, supplier, expense and staff member —
          connected, and visible as it happens.
        </p>
        <p className="lp-strong-line">
          Set it up yourself, in your own language, without a single line of code.
        </p>

        <div className="lp-audience">
          <p className="lp-eyebrow lp-eyebrow--rose lp-eyebrow--center">
            What does this mean for you?
          </p>
          <div className="lp-chips" role="tablist" aria-label="Who are you?">
            {AUDIENCES.map((a) => (
              <button
                key={a.key}
                type="button"
                role="tab"
                aria-selected={audience === a.key}
                className={`lp-chip${audience === a.key ? " lp-chip--solid" : ""}`}
                onClick={() => setAudience(a.key)}
              >
                {a.label}
              </button>
            ))}
          </div>
          {(() => {
            const a = AUDIENCES.find((x) => x.key === audience) ?? AUDIENCES[0];
            return (
              <div className="lp-audience__body">
                <h3>{a.title}</h3>
                <p>{a.body}</p>
                <ul className="lp-checks">
                  {a.points.map((point) => (
                    <li key={point}>{point}</li>
                  ))}
                </ul>
              </div>
            );
          })()}
        </div>
      </section>

      <section className="lp-split" id="features">
        <div className="lp-split__text">
          <p className="lp-eyebrow lp-eyebrow--rose">Point of sale</p>
          <h2 className="lp-h2">Sell in seconds — and still send a proper receipt.</h2>
          <p className="lp-body">
            A counter screen built for people who are busy: search or scan, add
            the customer, take the money and print. The receipt carries your own
            header and footer, because it is the shop's receipt - not a
            template's.
          </p>
          <ul className="lp-checks">
            <li>Find items fast, split payments, apply a discount or tax line</li>
            <li>Receipts with your shop name, footer note and <strong>custom sale fields</strong></li>
            <li>Every sale and return stays in the ledger - nothing is silently deleted</li>
            <li>A desktop app made for the counter PC</li>
          </ul>
          <a href="#ai" className="lp-link">See what the assistant can tell you <span aria-hidden>&#8594;</span></a>
        </div>
        <div className="lp-split__art" aria-hidden="true">
          <div className="lp-mock">
            <div className="lp-mock__head">
              <span>Sale — Counter 1</span>
              <span className="lp-dot" />
            </div>
            <div className="lp-mock__row"><span>Milk 1L</span><span>2 &times; 180</span><b>360</b></div>
            <div className="lp-mock__row"><span>Bread large</span><span>1 &times; 120</span><b>120</b></div>
            <div className="lp-mock__row"><span>Eggs (dozen)</span><span>1 &times; 340</span><b>340</b></div>
            <div className="lp-mock__sum"><span>Total</span><b>Rs. 820</b></div>
            <div className="lp-mock__actions">
              <span className="lp-mini-btn">Cash</span>
              <span className="lp-mini-btn">Card</span>
              <span className="lp-mini-btn lp-mini-btn--strong">Print receipt</span>
            </div>
            <p className="lp-mock__foot">Stock already moved · customer attached</p>
          </div>
        </div>
      </section>

      <section className="lp-split lp-split--flip" id="inventory">
        <div className="lp-split__text">
          <p className="lp-eyebrow lp-eyebrow--rose">Live inventory</p>
          <h2 className="lp-h2">Stock that counts itself, while you serve customers.</h2>
          <p className="lp-body">
            Every sale takes units out; every purchase adds them back. The count
            you see is the count on the shelf - no evening data entry, no
            discovering an empty shelf in front of a customer.
          </p>
          <ul className="lp-checks">
            <li>Products, categories and units set up once, reused everywhere</li>
            <li>Low-stock warnings before you run out, on the screens you already use</li>
            <li>A movement log for every item: sold, purchased, adjusted, returned</li>
            <li>Stock valuation you can pull from the report screen any time</li>
          </ul>
          <a href="#reports" className="lp-link">See the stock report <span aria-hidden>&#8594;</span></a>
        </div>
        <div className="lp-split__art" aria-hidden="true">
          <div className="lp-mock">
            <div className="lp-mock__head"><span>Stock on hand</span><span>Today</span></div>
            <table className="lp-mock__table">
              <tbody>
                <tr><td>Milk 1L</td><td>124</td><td><span className="lp-badge lp-badge--ok">OK</span></td></tr>
                <tr><td>Bread large</td><td>18</td><td><span className="lp-badge lp-badge--warn">Low</span></td></tr>
                <tr><td>Tea 950g</td><td>6</td><td><span className="lp-badge lp-badge--bad">Low</span></td></tr>
                <tr><td>Sugar 1kg</td><td>210</td><td><span className="lp-badge lp-badge--ok">OK</span></td></tr>
              </tbody>
            </table>
            <p className="lp-mock__foot">2 items need ordering · flagged automatically</p>
          </div>
        </div>
      </section>

      <section className="lp-split" id="purchases">
        <div className="lp-split__text">
          <p className="lp-eyebrow lp-eyebrow--rose">Purchases &amp; expenses</p>
          <h2 className="lp-h2">What you buy and what it really cost, in the same books.</h2>
          <p className="lp-body">
            Supplier bills, payments and running expenses stop living in
            drawers. Record them once and they feed the purchase history, the
            stock count and the profit figure.
          </p>
          <ul className="lp-checks">
            <li>Supplier invoices with items, quantities and cost price</li>
            <li>Expenses for rent, bills, salaries and the small things</li>
            <li>Purchases and expenses both appear in the same reports</li>
            <li>Know what you owe and what you are owed, without a phone call</li>
          </ul>
          <a href="#reports" className="lp-link">See the profit picture <span aria-hidden>&#8594;</span></a>
        </div>
        <div className="lp-split__art" aria-hidden="true">
          <div className="lp-mock">
            <div className="lp-mock__head"><span>This month</span><span>Live</span></div>
            
            <div className="lp-mock__sum"><span>Sales</span><b>Rs. 486,200</b></div>
            <div className="lp-mock__row"><span>Purchases</span><b>Rs. 291,400</b></div>
            <div className="lp-mock__row"><span>Expenses</span><b>Rs. 38,900</b></div>
            <div className="lp-mock__sum"><span>Gross profit</span><b>Rs. 155,900</b></div>
            <p className="lp-mock__foot">3 outstanding supplier bills · 2 customer credits</p>
          </div>
        </div>
      </section>

      <section className="lp-split lp-split--flip lp-split--soft" id="builder">
        <div className="lp-split__text">
          <p className="lp-eyebrow lp-eyebrow--rose">Do it yourself (no-code)</p>
          <h2 className="lp-h2">Stop waiting for IT to make a simple change.</h2>
          <p className="lp-body">
            When your business changes, your software should too - immediately.
            With the <strong>Business Builder</strong>, change a field, a list or
            a form yourself in minutes. No developer, no budget approval, no
            waiting weeks for a ticket.
          </p>
          <ul className="lp-checks">
            <li>Build lists for anything: vehicles, repairs, students, fees, bookings</li>
            <li>Add fields, pick a type, choose who can see and edit them</li>
            <li>Change a form or workflow right now - the shop keeps selling meanwhile</li>
            <li>Receipts, warnings and colours in your own language</li>
            <li>Archive a list instead of deleting history; the Recycle bin holds the rest</li>
          </ul>
          <Link to="/signup" className="lp-link">Build your first list <span aria-hidden>&#8594;</span></Link>
        </div>
        <div className="lp-split__art" aria-hidden="true">
          <div className="lp-mock lp-mock--builder">
            <div className="lp-mock__head"><span>Business Builder</span><span>3 lists</span></div>
            <div className="lp-mock__field"><span>List name</span><b>Repair Jobs</b></div>
            <div className="lp-mock__field"><span>Field</span><b>Vehicle no.</b><em>text</em></div>
            <div className="lp-mock__field"><span>Field</span><b>Job type</b><em>choice</em></div>
            <div className="lp-mock__field"><span>Field</span><b>Amount</b><em>money</em></div>
            <div className="lp-mock__field"><span>Field</span><b>Status</b><em>status</em></div>
            <div className="lp-mock__actions">
              <span className="lp-mini-btn">+ Add field</span>
              <span className="lp-mini-btn lp-mini-btn--strong">Save list</span>
            </div>
            <p className="lp-mock__foot">Usable in the app immediately - no deploy</p>
          </div>
        </div>
      </section>

      <section className="lp-split" id="platform">
        <div className="lp-split__text">
          <p className="lp-eyebrow lp-eyebrow--rose">One platform</p>
          <h2 className="lp-h2">Stop paying for many tools that don't talk to each other.</h2>
          <p className="lp-body">
            Every time your team switches between apps, data gets lost and time
            gets wasted. Universal POS System replaces the disconnected stack - till,
            stock sheet, purchase book, expense folder and report template -
            with <strong>one system</strong> where everything is always in sync.
          </p>
          <ul className="lp-checks">
            <li>Cut the tool count: sell, buy, spend, report - one login</li>
            <li>A sale updates stock, the day's total and the customer balance at once</li>
            <li>Supplier bills and expenses stay attached to the shop they belong to</li>
            <li>See the full picture of the business in one dashboard</li>
            <li>Staff roles instead of shared passwords: owner, manager, cashier</li>
          </ul>
          <Link to="/signup" className="lp-link">Start with one shop, add the next later <span aria-hidden>&#8594;</span></Link>
        </div>
        <div className="lp-split__art" aria-hidden="true">
          <div className="lp-mock lp-mock--hud">
            <div className="lp-mock__head"><span>Universal POS System</span><span>Today</span></div>
            <div className="lp-hud">
              <div className="lp-hud__tile lp-hud__tile--rose"><b>Rs. 48,320</b><span>Sales today</span></div>
              <div className="lp-hud__tile"><b>37</b><span>Receipts</span></div>
              <div className="lp-hud__tile"><b>4</b><span>Low stock</span></div>
              <div className="lp-hud__tile"><b>Rs. 9,800</b><span>To collect</span></div>
            </div>
            <div className="lp-mock__row"><span>Last sale</span><span>Milk 1L - card</span><b>360</b></div>
            <div className="lp-mock__row"><span>Yesterday</span><span>23 receipts</span><b>41,120</b></div>
            <p className="lp-mock__foot">One dashboard, every part of the shop</p>
          </div>
        </div>
      </section>

      <section className="lp-split lp-split--flip lp-split--soft" id="ai">
        <div className="lp-split__text">
          <p className="lp-eyebrow lp-eyebrow--rose">AI assistant, in your language</p>
          <h2 className="lp-h2">Ask your shop a question. Get the number, not a lecture.</h2>
          <p className="lp-body">
            Type or speak in <strong>English, Urdu or Roman Urdu</strong>. The
            assistant reads your own data and answers in one line - ask
            &ldquo;aaj ki total sale kitni hai?&rdquo; and get today's total, not a
            course in accounting. Every answer shows the query it ran, the tokens
            it used and what it cost.
          </p>
          <ul className="lp-checks">
            <li>Questions in English, Urdu and Roman Urdu - typed or spoken</li>
            <li>Voice in, voice out: press the microphone, talk, listen</li>
            <li>Read-only by design: answers come from guarded SELECT queries, never edits</li>
            <li>Transparent: the SQL, token count and cost sit under every answer</li>
            <li>The owner adds and controls the OpenAI key from inside the shop</li>
          </ul>
          <Link to="/signup" className="lp-link">Try the assistant in your own shop <span aria-hidden>&#8594;</span></Link>
        </div>
        <div className="lp-split__art" aria-hidden="true">
          <div className="lp-chat">
            <div className="lp-chat__head">
              <span className="lp-chat__avatar">AI</span>
              <div><b>Shop assistant</b><span>reads your data, read-only</span></div>
            </div>
            <div className="lp-bubble lp-bubble--me">aaj ki total sale kitni hai?</div>
            <div className="lp-bubble lp-bubble--ai">
              Today you have <b>14 sales</b> and <b>Rs. 42,850</b> in sales.
              Top item: Milk 1L, 9 sold.
            </div>
            <div className="lp-bubble lp-bubble--me" lang="ur">اس مہینے کتنا خرچ ہوا؟</div>
            <div className="lp-bubble lp-bubble--ai">
              This month's expenses total <b>Rs. 38,900</b>. Rent is the largest
              line at Rs. 18,000 - three entries.
            </div>
            <div className="lp-chat__meta">
              <span>SELECT ...</span><span>412 tokens</span><span>$0.0004</span>
            </div>
          </div>
        </div>
      </section>

      <section className="lp-split lp-split--soft" id="agent">
        <div className="lp-split__text">
          <p className="lp-eyebrow lp-eyebrow--rose">New: standalone AI Agent</p>
          <h2 className="lp-h2">Happy with your current software? Take just the AI.</h2>
          <p className="lp-body">
            You don't have to move your shop to get the assistant. The{" "}
            <strong>Universal POS System AI Agent</strong> is a small app that connects
            <strong> read-only</strong> to the database you already use —
            SQLite, MySQL, PostgreSQL, local or cloud (Supabase, Neon,
            Railway) — and answers your questions in{" "}
            <strong>English, Urdu or Roman Urdu</strong>. Your POS keeps
            running exactly as it is.
          </p>
          <ul className="lp-checks">
            <li>AI-only account: sign up in a minute, <strong>no POS shop created</strong></li>
            <li>Auto-detects a local database, or connect a server / paste a cloud URL</li>
            <li>Test-connection step before anything is indexed</li>
            <li>Strictly read-only: single guarded SELECT queries, never edits</li>
            <li>Use <strong>Universal POS System AI</strong> (no key needed) or your own OpenAI key</li>
            <li>Nothing leaves your computer except the question and the table structure</li>
          </ul>
          <div className="lp-cta-row" style={{ marginTop: 14 }}>
            <Link to="/agent/signup" className="lp-btn lp-btn--rose">
              Get the AI Agent — no POS needed <span aria-hidden>&#8594;</span>
            </Link>
            <Link to="/agent/install" className="lp-link">
              How the install works
            </Link>
          </div>
        </div>
        <div className="lp-split__art" aria-hidden="true">
          <div className="lp-mock">
            <div className="lp-mock__head"><span>AI Agent</span><span>MySQL · 34 tables</span></div>
            <div className="lp-mock__row"><span>Connected</span><span>read-only · tested</span><b>OK</b></div>
            <div className="lp-mock__row"><span>Asked</span><span>is mahine sab se zyada kya bika?</span></div>
            <div className="lp-mock__sum"><span>Answer</span><b>Milk 1L — 9 sold</b></div>
            <div className="lp-mock__row"><span>Behind it</span><span>one SELECT query</span><b>read-only</b></div>
            <p className="lp-mock__foot">Your database stays exactly where it is</p>
          </div>
        </div>
      </section>

      <section className="lp-split" id="reports">
        <div className="lp-split__text">
          <p className="lp-eyebrow lp-eyebrow--rose">Reports</p>
          <h2 className="lp-h2">Answers on demand - not a month-end archaeology project.</h2>
          <p className="lp-body">
            Reports are built from the live ledger, so they are ready when you
            ask. By day, by product, by expense, by stock or by outstanding - and
            the numbers agree with the till, because they come from the same rows.
          </p>
          <ul className="lp-checks">
            <li>Sales summary and day-by-day sales for any date range</li>
            <li>Best-selling products, so you stop guessing what to reorder</li>
            <li>Expenses by category and outstanding balances by customer</li>
            <li>Stock valuation and movement history per item</li>
            <li>Managers and owners see reports; cashiers do not</li>
          </ul>
        </div>
        <div className="lp-split__art" aria-hidden="true">
          <div className="lp-mock">
            <div className="lp-mock__head"><span>Sales - last 7 days</span><span>Rs. 48,320 today</span></div>
            <div className="lp-bars">
              {[42, 61, 38, 74, 55, 88, 96].map((h, i) => (
                <span key={i} style={{ height: `${h}%` }} />
              ))}
            </div>
            <div className="lp-mock__row"><span>Best seller</span><span>Milk 1L</span><b>9</b></div>
            <div className="lp-mock__row"><span>Lowest margin</span><span>Bread large</span><b>4%</b></div>
            <p className="lp-mock__foot">Data as of this minute - not last month's export</p>
          </div>
        </div>
      </section>

      <section className="lp-split lp-split--flip" id="multi">
        <div className="lp-split__text">
          <p className="lp-eyebrow lp-eyebrow--rose">Multi-shop platform</p>
          <h2 className="lp-h2">One shop today. Five shops next year. Nothing starts over.</h2>
          <p className="lp-body">
            Each shop is a tenant with its own products, customers, staff, sales
            and settings - and its own AI usage. Adding a branch never means
            mixing two sets of books.
          </p>
          <ul className="lp-checks">
            <li>A login only ever sees its own shop's data</li>
            <li>The platform console lists every shop: owner, users, schema and AI spend</li>
            <li>The platform owner can browse any shop as its owner - no shared passwords</li>
            <li>Deactivating a shop blocks its logins and ends live sessions immediately</li>
            <li>Self-service signup: a new shop registers and is isolated from minute one</li>
          </ul>
          <Link to="/signup" className="lp-link">Register your shop <span aria-hidden>&#8594;</span></Link>
        </div>
        <div className="lp-split__art" aria-hidden="true">
          <div className="lp-mock">
            <div className="lp-mock__head"><span>Platform console</span><span>2 shops</span></div>
            <div className="lp-shop"><b>KHAN</b><span>Owner: ALI</span><em>3 users</em></div>
            <div className="lp-shop"><b>Al-Madina</b><span>Owner: Ahmed</span><em>2 users</em></div>
            <div className="lp-shop lp-shop--ghost"><b>+ New shop</b><span>self-service signup</span><em>isolated</em></div>
            <p className="lp-mock__foot">Each row is a separate ledger</p>
          </div>
        </div>
      </section>

      <section className="lp-band">
        <div className="lp-band__inner">
          <h2 className="lp-h2 lp-h2--light">Built to be trusted with the day's takings.</h2>
          <p className="lp-sub lp-sub--light">
            The boring guarantees that let a shop leave the paper register behind.
          </p>
          <div className="lp-promises">
            {PROMISES.map((p) => (
              <div className="lp-promise" key={p.title}>
                <span className="lp-promise__icon" aria-hidden>&#9679;</span>
                <h3>{p.title}</h3>
                <p>{p.body}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="lp-section lp-section--soft" id="pricing">
        <p className="lp-eyebrow lp-eyebrow--rose lp-eyebrow--center">Pricing</p>
        <h2 className="lp-h2" style={{ textAlign: "center" }}>
          Start with one shop. Pay only for the shops you run.
        </h2>
        <p className="lp-sub" style={{ textAlign: "center" }}>
          Every plan includes the till, inventory, purchases, expenses, reports
          and the AI assistant. The assistant uses your own OpenAI key - so you
          only ever pay per question, never per seat. Running another POS
          already? The AI Agent plan gives you just the AI, read-only, on your
          existing database.
        </p>

        <div className="lp-prices">
          <div className="lp-price">
            <h3>Single shop</h3>
            <p className="lp-price__amount">Free to start</p>
            <ul className="lp-checks">
              <li>Point of sale, receipts and custom sale fields</li>
              <li>Live inventory with low-stock warnings</li>
              <li>Purchases, suppliers and expenses</li>
              <li>All reports and the audit log</li>
              <li>AI assistant in English, Urdu and Roman Urdu</li>
              <li>One owner plus manager and cashier logins</li>
            </ul>
            <Link to="/signup" className="lp-btn lp-btn--rose lp-btn--block">
              Create your shop
            </Link>
            <p className="lp-price__note">No credit card.</p>
          </div>

          <div className="lp-price lp-price--featured">
            <span className="lp-price__tag">Built for growing chains</span>
            <h3>Multi-shop cloud</h3>
            <p className="lp-price__amount">Per active shop</p>
            <ul className="lp-checks">
              <li>Everything in Single shop</li>
              <li>Unlimited shops, each fully isolated</li>
              <li>Platform console with tenant drill-down</li>
              <li>Per-shop AI usage and cost tracking</li>
              <li>Nightly backups and one-click restore</li>
              <li>Owner, manager and cashier roles per shop</li>
            </ul>
            <Link to="/signup" className="lp-btn lp-btn--navy lp-btn--block">
              Create your first shop
            </Link>
            <p className="lp-price__note">
              Add shops from the console as you grow - billing is arranged with us, no surprise metering.
            </p>
          </div>

          <div className="lp-price">
            <span className="lp-price__tag">Keep your current software</span>
            <h3>AI Agent only</h3>
            <p className="lp-price__amount">Free to start</p>
            <ul className="lp-checks">
              <li>AI answers from your existing database — read-only</li>
              <li>SQLite, MySQL, PostgreSQL, local or cloud</li>
              <li>English, Urdu and Roman Urdu, typed or spoken</li>
              <li>Universal POS System AI included — no API key needed</li>
              <li>AI-only account: no POS shop, no data uploaded</li>
              <li>Usage visible in your platform console</li>
            </ul>
            <Link to="/agent/signup" className="lp-btn lp-btn--rose lp-btn--block">
              Get the AI Agent
            </Link>
            <p className="lp-price__note">
              Your POS stays as it is. The agent never writes to your database.
            </p>
          </div>
        </div>
      </section>

      <section className="lp-contact" id="contact">
        <h2 className="lp-h2 lp-h2--light">Two ways in.</h2>
        <p className="lp-sub lp-sub--light">
          Already running a shop? Get the desktop app and sign in. Opening one
          today? Register in a minute and the assistant will greet you with your
          first answer.
        </p>
        <div className="lp-cta-row lp-cta-row--center">
          <Link to="/signup" className="lp-btn lp-btn--rose lp-btn--lg">
            Create your shop <span aria-hidden>&#8594;</span>
          </Link>
          <Link to="/download" className="lp-btn lp-btn--light lp-btn--lg">
            Download the app
          </Link>
        </div>
        <p className="lp-contact__note">
          No credit card · Desktop app for Windows
        </p>
      </section>

      <footer className="lp-footer">
        <div className="lp-footer__grid">
          <div>
            <Link to="/" className="lp-brand lp-brand--dark">
              <span className="lp-brand__mark">U</span>
              <span>Universal <em>POS</em> System</span>
            </Link>
            <p>
              The point of sale that answers your questions - in English, Urdu
              and Roman Urdu.
            </p>
          </div>
          <div>
            <h4>Product</h4>
            <a href="#features">Point of sale</a>
            <a href="#inventory">Inventory</a>
            <a href="#purchases">Purchases &amp; expenses</a>
            <a href="#builder">Business Builder</a>
            <a href="#ai">AI assistant</a>
            <a href="#agent">AI Agent (any database)</a>
            <a href="#reports">Reports</a>
          </div>
          <div>
            <h4>Platform</h4>
            <a href="#multi">Multi-shop</a>
            <a href="#pricing">Pricing</a>
            <a href="#why">Why Universal POS System</a>
            <a href="#contact">Contact</a>
          </div>
          <div>
            <h4>Get started</h4>
            <Link to="/signup">Create a shop</Link>
            <Link to="/agent/signup">Get the AI Agent only</Link>
            <Link to="/download">Download the app</Link>
            <Link to="/guides">Docs</Link>
            <Link to="/support">Support</Link>
          </div>
        </div>
        <p className="lp-footer__base">
          &copy; {new Date().getFullYear()} Universal POS System - built for shops that count every rupee.
        </p>
      </footer>
    </div>
  );
}
