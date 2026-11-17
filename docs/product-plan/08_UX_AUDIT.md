# 08: UX and UI audit

**Method and limits.** The QA feedback was unspecific, so this audit combines (a) a heuristic review of the source of every interface, (b) what I saw while driving the shop console, phone screen and developer portal in a browser during the integration and portal sessions (13 Nov), and (c) the new requirements. It was **not** a usability test with shop owners. Task M10.1 runs one (5 participants: 3 owners, 2 salesmen, Urdu-first) **before** the redesign work and again after, so changes are tied to observed problems. Each item below names the issue, the evidence, and the change.

## 1. Cross-cutting problems
| # | Problem | Evidence | Change |
|---|---|---|---|
| X1 | Setting up a shop needs a command line | Agent: `python -m munshi_agent enroll --cloud … --code … --db …`; Abdul's discovery prints a URL with a token to paste | Desktop installer + first-run wizard (§2.1); no terminal ever |
| X2 | Two different UIs on the PC for one job | Abdul's setup screen at `127.0.0.1:8765` and the shop console in a browser | Both become screens inside Munshi Desktop; same components and strings |
| X3 | Demo data mixed with real data | "Explore with sample data" sits in the real account menu (`shell.js:48`), and preview tags appear on real screens | Sample data only in a clearly separate "Try a demo shop" mode, available before sign-in or from Help, with a persistent banner |
| X4 | Interface defaults to English | `i18n.js` falls back to `en` unless the browser is Urdu | Default Urdu (RTL) for new installs; language chosen on the first screen; English one tap away |
| X5 | Language switch reloads the app | `setLang` then `ctx.restart()` | Re-render in place; keep the route and form state |
| X6 | "Offline" states are vague | A shop PC offline produces a generic error on the phone | Explicit status everywhere: "Shop PC offline since 14:02. Answers need the PC on and connected." with what still works |
| X7 | Money in USD shown to shop owners | Abdul's "Estimated provider cost" in Settings and Ask | Keep the data. Owners see "Questions used 412 of 1,000 this month"; token/USD detail goes under "Details" (needs approval, Q-A2) |
| X8 | Inconsistent terms | "entry", "draft", "record", "Add your records", "Import" | A glossary (Urdu + English) applied to all strings: *Sale, Payment, Expense, Purchase; Save; Undo*; one verb per action |
| X9 | Confirmations differ by screen | PIN dialog vs confirm dialog vs typed confirmation | Three levels only: undoable (no prompt, show Undo toast), sensitive (PIN), destructive (PIN + typed word) |
| X10 | Accessibility not verified | No screen-reader or keyboard-only pass; RTL of new strings untested | WCAG 2.2 AA checklist per screen; axe-core in CI for web; TalkBack pass on Android |

## 2. Shop owner and staff: Munshi Desktop
### 2.1 First run (new)
1. Language → 2. Sign in or create the shop (owner phone OTP) → 3. "Where is your shop data?" with three cards: *I use NexoPOS* (auto-detected) / *I have another system* (Abdul's discovery, now a guided wizard) / *Start fresh with Munshi* (Category 2 local DB) → 4. Recovery key screen (Category 2) → 5. Pair your phone (QR) → 6. Choose access mode (Strict default; explains Trusted) → 7. Optional WhatsApp → 8. Done, with a status card.
Every step can be skipped and resumed from a "Finish setup" checklist on Today (the existing `/api/setup` steps already model this).

### 2.2 Existing screens
| Screen | Issue | Change |
|---|---|---|
| Today | Dense numbers; no clear "what needs me now" | Top: *Needs your attention* (approvals, low stock, overdue customers, PC/backup warnings); below: today's figures; one primary action "New sale" |
| Ask | Answer and history compete; voice button not prominent on desktop; recent AI activity table (Abdul) in the main flow | Large mic + text box; answers as cards with "Hear it" and "Was this right?"; move AI activity to Settings → Usage |
| Customers | Ledger readable, but setting a limit asks for the PIN with no explanation | Explain before asking: "Owner PIN needed to change credit limits"; show limit vs balance as a bar |
| Money / Stock / Reports | Tabs with similar filters behave differently | One shared period picker and filter bar component |
| Import / Scan | Upload errors (413/415/501) shown as raw reasons | Human messages + what to do; preview before save (exists) gets clearer column mapping |
| Settings | Many unrelated sections on one long page (plan, team, PIN, connections, data, now discovery and AI usage) | Split into: Shop, Team, Devices, Data source, Access & approvals, WhatsApp, Backups, Plan & usage, Privacy |
| Approval card (Abdul) | Technical wording (fields/filters) | Plain sentence first ("Munshi wants to read customer balances for Ali, to answer: 'Ali ka hisab?'"), technical detail expandable; big Allow / Deny; countdown |
| Window behaviour | n/a (new) | Closing the window minimizes to tray; the tray icon shows PC status (online, offline, approvals waiting); "Quit" warns that phones and WhatsApp will stop working |

## 3. Munshi Mobile (Android)
| Issue | Change |
|---|---|
| Voice-first talk screen is good, but there is no persistent shop or connection indicator | Header chip: shop name + PC status dot + mode (Strict/Trusted) |
| Answers needing confirmation feel like errors | Confirmation as a friendly question with two big buttons ("Haan, yehi" / "Badlein") |
| No approvals inbox (new) | Notification → approval screen with the plain sentence, Allow/Deny, biometric |
| Pairing (new) | Scan QR → shows three words to compare with the PC → waiting state → success |
| Errors when the PC is off | Explicit state with the last-seen time and a "Remind me when it's back" option |
| Microphone permission denial dead-ends | Explain why, link to system settings, offer typing |

## 4. WhatsApp (new conversational UX)
- Short replies (≤ 2 sentences, figures first), in the sender's language and script; Roman Urdu stays Roman.
- Confirmation by "1 / 2" replies; "help" or "madad" lists examples.
- Strict mode: "Approval needed on your phone or PC. I'll answer here once approved (60 s)."
- Never reply to unknown senders (they are the shop's customers).

## 5. Website (new)
Home (one sentence value proposition, Urdu/English toggle, download buttons), Features, How it works (3 steps), Pricing placeholder ("Free during pilot"), Docs (setup, BYO databases, WhatsApp, privacy), Download (Windows installer with SHA-256 and signature info, Android Play Store link + APK), Privacy policy, Terms, Contact, a small footer link "Team sign-in" → `console.` (shows nothing unless reached from an allowed IP and authenticated).

## 6. Team console (developers and ops)
| Issue | Change |
|---|---|
| Two separate consoles (staff `/admin`, dev `/dev`) with different sign-ins | One console, role-gated sections: Monitoring (current portal), Shops & devices, Entitlements, WhatsApp health, Security feed, Settings, Audit |
| Portal tested only at one width, dark mode | Test light mode, keyboard-only path, 1280 px and 1920 px |
| Raw-content reveal flow good; reason free-text | Add reason presets + free text ("Support ticket #", "Bug investigation") |

## 7. Design system consistency
Keep `tokens.css`, `components.css` and `lib.js` as the single design system for desktop, mobile and console (they already are for the web apps). The website uses the same tokens compiled into Astro. Add components: StatusChip, ApprovalCard, PeriodPicker, FilterBar, Stepper (wizard), EmptyState variants (no data, offline, not permitted, not configured), Banner (demo/offline/update).

## 8. Acceptance (UX)
- Usability test after M10: each of 6 core tasks (sign in, ask by voice, record a sale, check a customer's balance, approve a request, pair a phone) completed unaided by ≥ 4 of 5 participants, median time per task reported against the first test.
- SUS score reported before and after (target +10 points).
- Zero WCAG 2.2 AA violations from axe-core on all web screens; manual TalkBack pass on mobile.
