# 06 — Decisions and external setup that need you

Everything below needs account ownership, a credential, or a product decision. The implementer builds every
integration without these, and each feature reports "not configured" cleanly until you finish its step.
Credentials go in the server's environment (a `.env` file next to the service, or the host's secret store).
**Never put them in the repository.**

## 1. Decisions only you can make

| ID | Decision | Recommendation | Default if you don't decide |
|---|---|---|---|
| **D1** ✅ decided 13 Nov 2026 | When to move the primary model off `gpt-4o-mini`. **OpenAI shuts it down on 14 Jan 2027.** | **Decision: build and ship on `gpt-4o-mini`, switch later.**<ul><li>T-09 still runs the evals on `gpt-6-luna` as well, so the switch is evidence-based.</li><li>The switch is a configuration change (`MUNSHI_LLM_MODEL=gpt-6-luna`, `MUNSHI_LLM_REASONING_EFFORT=none`), not a code change.</li><li>**It must happen before 14 Jan 2027.**</li></ul> | — |
| **D2** | The compaction trigger. You asked for 60% of the context window, which is 76.8k tokens on `gpt-4o-mini` and 630k on `gpt-6-luna`. | Keep 60% **and** an absolute cap of 8,000 tokens, which keeps every prompt small and cheap | Both, as recommended (`MUNSHI_MEMORY_COMPACTION_MAX_TOKENS=8000`). Set it to `0` for pure 60%. |
| **D3** | TTS provider per language. xAI does not document Urdu, Punjabi or Pashto speech. | Run the listening test in `05` §2.5. The expected outcome is Azure for ur, ps and pa, and xAI for en. | xAI for everything if only `XAI_API_KEY` is set; browser speech if nothing is set |
| **D4** | Whether Munshi should ever write into NexoPOS (entries, stock corrections). | Not now. If yes later, write through the NexoPOS REST API via a separate agent capability. | Cloud journal only; POS untouched |
| **D5** | Native-speaker review: of the Punjabi and Pashto eval cases, and of 20 replies per language; plus 30 voice recordings for the STT evaluation. | Ask a Punjabi speaker and a Pashto speaker for one hour each | Evals for those languages are reported as "unreviewed" |
| **D6** | Plans and prices on the staff billing page (`MUNSHI_PLANS`), and the PKR/USD rate used for cost display (`MUNSHI_USD_PKR`) | Set them when pricing is decided | Billing shows costs in USD and has no plan prices |

## 2. Credentials and accounts

### 2.1 OpenAI (primary model, the memory supervisor and compaction by default)
- **Sign up:** https://platform.openai.com/signup. Create a project, then an API key at https://platform.openai.com/api-keys.
- **Account type:** a pay-as-you-go organisation with billing enabled. Set a monthly budget limit under Settings → Limits.
- **Environment:**
  - `OPENAI_API_KEY=sk-...`
  - `MUNSHI_LLM_PROVIDER=openai`
  - `MUNSHI_LLM_MODEL=gpt-4o-mini`
  - after D1: `MUNSHI_LLM_MODEL=gpt-6-luna` and `MUNSHI_LLM_REASONING_EFFORT=none`
- **Verify:**
  1. Run `python -m munshi_cloud check-config`. It should report "openai: ok (model gpt-4o-mini reachable)".
  2. Ask "aaj ki bikri" in Urdu script; the reply should be Urdu.
  3. Check that the developer portal shows the request with token counts.

### 2.2 xAI (speech to text, and text to speech for English)
- **Sign up:** https://console.x.ai. Create an API key and add credits under billing.
- **Environment:**
  - `XAI_API_KEY=xai-...`
  - `MUNSHI_STT_PROVIDER=xai`
  - `MUNSHI_STT_MODEL=grok-voice-transcribe-2.0`
  - `MUNSHI_TTS_ROUTES=en:xai,...`
  - `MUNSHI_TTS_VOICE=eve` (list the voices with `GET https://api.x.ai/v1/tts/voices`)
- **Pricing [V]:** STT $0.10/hour (REST), TTS $15 per 1M characters.
- **Verify:**
  1. `check-config` reports "xai: ok (voices listed)".
  2. On a phone, tap the microphone and say "aaj ki bikri". The request log shows `stt_ms` and `stt_confidence`.

### 2.3 Azure AI Speech (Urdu, Pashto and Punjabi voices; Pashto and Punjabi recognition)
- **Sign up:** https://portal.azure.com. Create a resource → "Speech service" (AI Services). Pick a region near Pakistan where Speech is offered (for example `centralindia` or `uaenorth`; check availability when you create it). The free F0 tier is enough for the pilot.
- **Environment:**
  - `AZURE_SPEECH_KEY=...`
  - `MUNSHI_TTS_REGION=<region>` and `MUNSHI_STT_REGION=<region>`
  - `MUNSHI_TTS_ROUTES=en:xai,ur:azure,ps:azure,pa:azure`
  - optional voices: `ur-PK-UzmaNeural` or `ur-PK-AsadNeural`; `ps-AF-LatifaNeural` or `ps-AF-GulNawazNeural`
- **Verify:**
  1. `check-config` reports "azure: ok (N voices)".
  2. Turn on "Speak the answers" and ask in Urdu. The reply audio should be Urdu.

### 2.4 WhatsApp Business (reminders, team invites)
**What you need:**
- a Meta Business portfolio, verified;
- a WhatsApp Business Account;
- a phone number not already registered on the WhatsApp app;
- an approved **utility** template for reminders.

**Steps:**
1. **Meta Business portfolio:** https://business.facebook.com. Create it, then complete Business Verification under Security Centre (documents for your business).
2. **Developer app:** https://developers.facebook.com/apps. Create an app of type "Business" and add the **WhatsApp** product.
3. **Phone number:** WhatsApp Manager → Phone numbers → Add. Verify it by SMS or voice. Note the **Phone number ID** and the **WhatsApp Business Account ID**.
4. **Permanent token:** Business settings → Users → System users → Add (Admin). Assign the app and the WABA. Generate a token with `whatsapp_business_messaging` and `whatsapp_business_management`, with no expiry.
5. **Reminder template:** WhatsApp Manager → Message templates → Create.
   - Category: **Utility**. Name: `payment_reminder`. Language: Urdu (`ur`), plus an English copy if you want it.
   - Body, with exactly three variables in this order (customer, amount, shop):
     `السلام علیکم {{1}}، آپ کی طرف {{2}} روپے باقی ہیں۔ مہربانی فرما کر ادا کر دیں۔ - {{3}}`
   - Wait for "Approved".
6. **Invite template (optional):** utility, `team_invite`, with variables {{1}} shop and {{2}} code.
7. **Webhook:** App → WhatsApp → Configuration → Webhook.
   - Callback URL: `https://<your-domain>/webhooks/whatsapp`. It must be HTTPS and publicly reachable.
   - Verify token: the same value as `WHATSAPP_VERIFY_TOKEN`.
   - Subscribe to `messages`.
8. **App secret:** App settings → Basic → App secret, for `WHATSAPP_APP_SECRET`.

**Environment:**
- `MUNSHI_WHATSAPP_PROVIDER=meta`
- `WHATSAPP_ACCESS_TOKEN=...`
- `WHATSAPP_PHONE_NUMBER_ID=...`
- `WHATSAPP_BUSINESS_ACCOUNT_ID=...`
- `WHATSAPP_APP_SECRET=...`
- `WHATSAPP_VERIFY_TOKEN=<long random string>`
- `WHATSAPP_GRAPH_VERSION=v25.0`. Check the latest version at https://developers.facebook.com/documentation/business-messaging/whatsapp/changelog/.
- `WHATSAPP_REMINDER_TEMPLATE=payment_reminder`
- `WHATSAPP_TEMPLATE_LANGUAGE=ur`
- `WHATSAPP_INVITE_TEMPLATE=team_invite`

**Verify:**
1. `check-config` reports "meta: ok (display number, quality rating)".
2. Settings → Connections shows the number and the template as Approved.
3. Send a reminder to your own number and receive it. Its status moves Sent → Delivered → Read.
4. Reply "STOP" from that phone; the next reminder to it is refused with "opted out".

**Alternative: Twilio.** Use https://www.twilio.com/console, then Messaging → WhatsApp senders. Approve a Content template.
- Environment: `MUNSHI_WHATSAPP_PROVIDER=twilio`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM=whatsapp:+92...`, `TWILIO_REMINDER_CONTENT_SID=HX...`

### 2.5 Hosting (needed for webhooks and phones outside your network)
- A server with a public HTTPS domain, behind Caddy or nginx; `/agent/ws` must be forwarded as a WebSocket. This is already documented in `MUNSHI_IMPLEMENTATION_STATUS.md` §9.
- Webhooks cannot reach `127.0.0.1`. For local testing, a tunnel such as `cloudflared tunnel` is enough.

### 2.6 Developer portal accounts
- After the owner commits main and checks out the portal branch, run:
  `python -m munshi_cloud create-developer --username <you> --role dev_admin`
  The password comes from `MUNSHI_DEV_PASSWORD` or a prompt.
- **Environment:**
  - `MUNSHI_PLUGINS=munshi_cloud.devportal`
  - `MUNSHI_DEV_PORTAL=1`
  - optional `MUNSHI_DEV_ALLOWED_IPS=203.0.113.0/24`
- **Verify:** `/dev/` shows the login. A shop-owner token gets 401 on `/api/dev/summary`.

## 3. What works with no external setup at all
- Every screen reads live POS data through the agent: Today, Customers, Ledger, Stock, Reports, Money (POS sales and purchases).
- These all work: entries recorded in Munshi, approvals, PIN, credit-limit overrides, settings, team invites (the code is shown on screen), CSV import, export and delete, the memory screens, the staff console panels, and the developer portal.
- Questions: catalogue questions are answered in English. Free-form questions, non-English answers, scanning and "Explain" need §2.1.
- Voice uses the browser's built-in speech until §2.2 or §2.3 is set up.
- Reminders are saved as "Waiting for WhatsApp setup" until §2.4 is done, then sent by the job.
