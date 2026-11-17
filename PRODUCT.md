# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

Every Munshi interface is web UI: the shop app (a PWA with a phone layout and a desktop layout), the website, the staff console and the developer portal. Munshi Desktop (Tauri, Windows) and Munshi Mobile (Capacitor, Android) wrap the same web UI in a native shell. The shells add native capabilities (tray, device keys in the Android Keystore, QR pairing). They do not bring a native design language.

## Users

**Primary: the shop owner.** A small Pakistani shop owner (kiryana, medical store, wholesaler). They think in Urdu first and use a phone more than the shop computer. Their job is to know the state of the business without opening ledgers: who owes them, what sold today, what is running low. They ask the books by voice, often mid-task at the counter, and record sales and payments by dictating them.

**Secondary: shop staff,** by role:
- **Accountant:** keeps entries and records correct, designs and imports Records tables.
- **Salesman:** adds sales and payments, and reads.
- **Viewer:** reads only.

**Internal audiences:** Munshi operators use the staff console (shops, devices, agents, usage, audit). Developers use the developer portal (requests, quality, evals, memory, errors). These are internal tools, not the product.

## Product Purpose

Munshi lets a shop owner ask their own books questions in their own language and get correct answers by voice or text. It also records sales, payments, expenses and purchases they dictate, keeps the khata (customer credit, ageing, limits), stock and expiry, and lets the owner build their own record tables (Records) without designing a database. Customer reminders on WhatsApp are planned.

Success means an Urdu-first owner can do the six core tasks without help: sign in, ask by voice, record a sale, check a customer's balance, approve a request, and pair a phone. They should trust every figure Munshi gives them.

## Positioning

The four claims below are confirmed, and together they define Munshi:

1. **Voice in your language.** Owners ask in Urdu, Roman Urdu, Punjabi, Pashto or English, mixed freely. Munshi answers in the language and script the owner used, and asks when it is not sure.
2. **The data stays on the shop computer.** The shop's records live encrypted on the shop PC, in a database the owner holds. Munshi's cloud never keeps a copy. Phones and WhatsApp reach the shop through the shop computer.
3. **Numbers are never invented.** Every figure comes from the shop's own rows, written into the answer by code, with the source rows available. The AI interprets the question. It never writes the numbers.
4. **Works with what the shop already has.** Munshi connects to the POS the shop already uses (NexoPOS is detected automatically, and other systems go through discovery), or the shop starts fresh with Munshi's own Records.

## Operating Context

- **The shop computer is the server.** The owner installs Munshi Desktop once. It runs the shop server and holds the database. If the PC is off, phones cannot get answers, and the interface must say so plainly.
- **Phones are paired, not set up.** On the desktop: Phones, then Add a phone, which shows a QR code. The phone scans it and both screens show the same three words. The owner presses Allow. Pairing works over the shop's Wi-Fi. Reaching the shop from outside that Wi-Fi goes through the cloud relay.
- **The owner controls access to POS data.** There are two modes:
  - **Strict:** Allow-once approvals, answerable on the PC or on the owner's paired phone.
  - **Trusted:** a time-limited, read-only, revocable, audited standing grant.

  Sensitive changes (for example credit limits) need the owner's PIN.
- **Confirmations come in three levels:**
  - **Undoable:** no prompt, and an Undo toast afterwards.
  - **Sensitive:** PIN.
  - **Destructive:** PIN plus a typed word.
- **Languages:** Urdu (RTL, Nastaliq script), Roman Urdu, Punjabi, Pashto and English. The interface currently ships in English and Urdu. The plan is for new installs to default to Urdu. Money is in rupees (Rs).
- **Surfaces:**
  - the website (EN and UR: home, features, downloads, support, team, privacy, terms);
  - the shop app: the phone talk screen, and the desktop console (Today, Ask, Customers, Money, Stock, Reports, Records, Import, Settings, Phones);
  - the desktop launcher and devices screens;
  - the Android launcher;
  - the staff console;
  - the developer portal.
- **Shared design system:** the web surfaces share `cloud/munshi_cloud/static/common/` (tokens, components, i18n, icons).

## Capabilities and Constraints

**Built:**
- Voice and text questions, using a vetted catalogue of questions first and a constrained AI interpreter second.
- Answers composed by code from query results.
- Read-only queries against the shop's POS through the desktop agent.
- Entries (sale, payment, expense, purchase), the khata with credit limits and ageing, stock and expiry, and file import.
- Records: custom tables with these value kinds: text, whole number, number, amount (Rs), date, yes/no, options. Records also supports CSV import and `.munshibak` backups that open only with the owner's recovery key.
- Roles, device pairing and revocation, and an append-only audit trail.

**Terminology** (one word per thing, in Urdu and English):
- entries: *Sale, Payment, Expense, Purchase*;
- actions: *Save, Undo*.

Words like "draft", "entry" and "record" must not be mixed for the same thing.

**Constraints:**
- No terminal, ever, for shop users.
- Owners never see tokens, model names or USD provider costs. Usage is shown as questions used against the quota.
- Demo or sample data appears only in a clearly separate demo mode, with a persistent banner.
- The UI hiding a control is never the security control: the server authorizes every protected action.

**Undecided** (do not design as if settled):
- iOS app: Android comes first, and iOS is later.
- Whether WhatsApp may record entries or only read them.
- Pricing: the site has a "Free during pilot" placeholder, but no pricing is decided.
- Domain and legal entity name.
- Whether shop users may still use the app in a browser once the native apps exist.
- Privacy notice legal text: the owner will supply it.

## Brand Commitments

**Name:** Munshi.

**Assets:**
- app icon: `cloud/munshi_cloud/static/app/icon.svg`;
- desktop icon source: `apps/desktop/icon-source.png`.

**Voice** (from the existing site and plans):
- plain, short sentences addressed to the owner as "you";
- figures first;
- a plain sentence before any technical detail, for example: "Munshi wants to read customer balances for Ali, to answer: 'Ali ka hisab?'";
- replies in the sender's language and script, so Roman Urdu stays Roman;
- friendly confirmations, never error-like ("Haan, yehi" / "Badlein").

## Evidence on Hand

**There are no users yet.** Munshi is at the prototype stage, with no pilot shops. Future work must not invent any of these:
- testimonials, customer names or logos;
- usage numbers or accuracy figures;
- pricing or press coverage.

**Real material available:**
- the website copy in `cloud/munshi_cloud/static/site/` (EN and UR);
- release metadata in `cloud/munshi_cloud/static/site/releases.json`;
- product and architecture docs in `docs/`;
- demo and sample data in `cloud/munshi_cloud/static/common/samples.js`, which must always be labelled as demo when shown.

## Product Principles

1. **Every figure is a fact.** A number on screen or in a voice answer must trace back to the shop's own rows. When Munshi is unsure, it asks. It never guesses.
2. **The shop's language comes first.** Urdu and RTL are a first-class default, not a translation layer. Mixed-language and Roman Urdu input is normal, not an edge case.
3. **The owner holds the keys.** Pairing, approvals, the PIN and access modes keep the owner in control. Munshi explains what it wants in plain words before asking for consent.
4. **Shop words, not system words.** Setup, errors and settings speak the owner's vocabulary. Technical detail sits behind "Details".
5. **State the situation honestly.** Offline PC, demo data, missing setup and missing permissions are always stated explicitly, with what still works and what to do next.

## Accessibility & Inclusion

- **Standard:** WCAG 2.2 AA on every screen. axe-core runs in CI for the web screens, with a manual TalkBack pass on Android and a keyboard-only path through the consoles.
- **RTL:** layout and new strings must be checked in Urdu as well as English.
- **Voice is never the only path.** If microphone permission is denied, the interface explains why it needs the microphone and offers typing.
- **Website:** Lighthouse scores of 95 or more for performance and accessibility.
