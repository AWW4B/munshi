<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/tezkhata-dark.png">
    <img src="brand/tezkhata-light.png" alt="Tez Khata" width="420">
  </picture>
</p>

# Tez Khata

A point-of-sale for shops in Pakistan that you can run by talking to it. Sell, keep stock, track udhaar and cash, and ask the assistant in Roman Urdu or English: it explains the screen and does ordinary jobs by operating the screens itself, asking you to confirm first.

**Website and downloads:** https://tezkhata.duckdns.org

| Folder / branch | What it is |
|---|---|
| `universapos` | Shop server (FastAPI), the screens (desktop app and website), the phone screen |
| `pos-ai` | Question-to-SQL engine and language handling |
| `desktop-app` | Windows app (Tauri) |
| `mobile-app` | Android app |
| `cloud` | Online service: assistant access, model proxy, phone relay |
| `deploy` | Server install scripts and runbook |
| `pos-agent` | Separate assistant for other POS systems |

How the project is organised: [CLAUDE.md](CLAUDE.md). Current state: [STATE.md](STATE.md). Changes: [CHANGELOG.md](CHANGELOG.md).
