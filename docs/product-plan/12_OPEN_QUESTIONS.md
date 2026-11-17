# 12: Open questions (need your decision)

Each has a recommended default. Sonnet must stop at the tasks that depend on an open item.

## A. Abdul Rehman's work
| # | Question | Why it matters | Recommendation | Blocks |
|---|---|---|---|---|
| Q-A1 | ~~Run his tests in a worktree?~~ **Answered yes; done 16 Nov.** Follow-up: may his test file be fixed for Windows (M0.1b), and does he want to do it himself? | 19 of his tests cannot run on Windows | He fixes it, or approves the M0.1b change | M0.1b, merge |
| Q-A2 | Shop users currently see **tokens and USD provider cost** (his AI usage panel). Change the presentation to "questions used / quota" with tokens and cost under "Details"? The data and endpoint stay. | USD and tokens confuse shop owners; also exposes our cost structure | Yes, change presentation; ask Abdul | M3.6, M10 |
| Q-A3 | Tool outputs in observability: store the **values the composer used** (encrypted, max 50 rows, 30 days), or only spec + row count? | You asked for tool outputs; those values are customer data in our database (allowed under U4, but it widens what we hold) | Composer inputs, encrypted, 30 days | M3.2 |
| Q-A4 | Should Abdul review the [U8] changes (protocol 1.1, policy broker, cloud mapping, doc wording) before they are merged? | His consent model is being extended | Yes, PR review by him | M5 |

## B. Platforms, hosting, cost
| # | Question | Recommendation | Blocks |
|---|---|---|---|
| Q-B1 | iOS app now or later? (needs a Mac, an Apple developer account, Secure Enclave + App Attest work) | Later; Android first (dominant in the target market) | M6 scope |
| Q-B2 | Monthly cloud budget ceiling for staging + production? | Tell me a number; I size the footprint in `11` §4 to fit | M1.8, M11 |
| Q-B3 | Domain name and legal entity name (for code signing, Meta, Play Store) | Register `.pk` or `.com` now; entity needed for Meta and code signing | M8, M9.0, M11 |
| Q-B4 | Use Google Play Integrity in addition to key attestation? (Google account setup, quota) | Yes, as a signal, not a hard block, in phase 1 | M6.8 |
| Q-B5 | After native apps exist, may shop users still use the shop app **in a browser** (no device key)? | No for production (it breaks U3); keep for development and the demo mode | M2.3, M10 |
| Q-B6 | Code-signing certificate: buy a standard OV certificate (hardware token or cloud HSM) or use a cloud signing service if eligible for your entity? | Decide once the entity exists; without it Windows SmartScreen warns on every install | M11 |

## C. WhatsApp and recovery
| # | Question | Recommendation | Blocks |
|---|---|---|---|
| Q-C1 | Can WhatsApp questions **record** sales/payments, or only read? | Read + create drafts that the owner confirms in the app | M9.4 |
| Q-C2 | Many shops already use the WhatsApp Business **app** on their number. Meta's coexistence support for onboarding such numbers must be verified for Pakistan and our setup; otherwise shops need a second number. Accept "second number" as the fallback? | Verify in M9.0; fallback = dedicated number | M9 |
| Q-C3 | OTP channel for phone verification and recovery: SMS provider, or WhatsApp authentication templates from a Munshi-owned WABA? | Munshi WABA authentication templates (cheaper, already needed), SMS as fallback | M2.6 |
| Q-C4 | Should Munshi become a Meta Tech Provider (required for Embedded Signup of other businesses' WABAs)? This needs Meta business verification and app review. | Yes; it is a prerequisite of U7 | M9.0 |

## D. Policy
| # | Question | Recommendation |
|---|---|---|
| Q-D1 | Default and maximum trusted-grant duration | Default 30 days, maximum 90, renewal reminder 3 days before |
| Q-D2 | Default device limit per shop (mobile) in the pilot plan | 5 |
| Q-D3 | Raw-content retention (U4) | 30 days (configurable 1–365 in the console) |
| Q-D4 | Privacy notice text shown to shops about AI request recording | You provide legal text; I provide a plain-language draft in M8 |
