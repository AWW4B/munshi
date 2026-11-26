# One shop computer, many phones

A business installs **Munshi Desktop** once. The desktop runs the shop's server. Each phone runs **Munshi Mobile** and connects to that
server over the shop's Wi-Fi after a short pairing. No phone needs its own setup or its own server, and nobody types a command.

```
                     shop Wi-Fi (private addresses only)
 Phone 1 ─┐  HTTPS: pinned server certificate + this phone's client certificate
 Phone 2 ─┼──────────────────────────────►  Munshi Desktop
 Phone 3 ─┘                                   └─ shop server (munshi-hub.exe; python -m munshi_cloud.hub in development)
                                                   ├─ 127.0.0.1:<random>   desktop window + /local device management (per-start secret)
                                                   ├─ 0.0.0.0:47843 (TLS)  phones
                                                   ├─ UDP 47844            "where are you now?" for phones that know this computer's id
                                                   └─ munshi.sqlite        the business's records (the single source of truth)
```

## Why this design

The cloud service already had everything a business needs: accounts and roles, entries, approvals, stock corrections, the assistant, device
identity and pairing (`devices/`). The shop server is **that same code**, run by the desktop with its database in the app's folder. So the
desktop and every phone use one set of rules and one database, and the cloud stays a separate deployment. The production proxy and online
service are not needed for any of this. Reaching the shop from outside its Wi-Fi is the one thing that needs them (see "Away from the shop Wi-Fi").

## Setting up (what the owner sees)

1. Install and open Munshi Desktop. It starts the shop server (the home page shows "Starting…", then "running").
2. First run: business name, owner username, password. That creates the business, the owner and registers this computer.
3. **Phones, Add a phone**: a QR code, plus the address, pairing code and check code for typing by hand.
4. On the phone: **Connect to shop computer, Scan**. The phone shows three words; the desktop shows the same three words with **Allow**.
5. Allowed: the phone opens the shop app. The owner signs in on the phone with their usual username and password.

The Phones page lists every device with its status (active, paused, removed), its connection (live updates, recently seen, offline) and
when it was added. It can rename, pause, resume or remove each phone. There is no fixed limit on the number of phones.

## Security

| Concern | What is done |
|---|---|
| What the QR code holds | The computer's addresses, its certificate fingerprint, a pairing id and an 8-character code. The code is single-use, lives 5 minutes and burns after 5 wrong tries. No account, password or long-lived secret. |
| Short-lived token is not enough | The phone also makes a key in the Android Keystore (secure hardware where present) and signs the claim with it. The owner then compares the three words on both screens and presses Allow. The QR code alone gets nothing. |
| Encryption and endpoint check | TLS 1.2+. The server's self-made certificate is trusted only if its SHA-256 fingerprint matches the one from the QR code. That holds for the native pairing calls and for the WebView (`ShopWebViewClient`). Pairing by hand uses a 10-character check code (50 bits of the fingerprint) instead. |
| Device authentication | After approval the server issues a client certificate for the phone's key, signed by a small device CA kept on the computer. Every request on the Wi-Fi listener must present it, and it must map to a device that is still active. |
| Sessions | A sign-in on a phone is bound to that phone. A session copied to another device, or made in the desktop window, is refused on the Wi-Fi listener. |
| Revocation | Removing or pausing a phone deletes its sessions and closes its live stream, and its certificate stops working at once. The phone cannot re-pair without the owner. |
| Token storage on the phone | The private key never leaves the Keystore. The client certificate and pin sit in app-private storage. The session token is in the WebView's storage for the shop origin, and it is useless without the key. |
| What phones can reach | `/app/`, `/common/` and the shop API. Never the staff console, operator API, agent link, `/local/*`, the public site or "delete all data". |
| Internet exposure | The Wi-Fi listener refuses any request from a non-private address, so a port forwarded from the internet answers nothing. Nothing is opened in the router (no UPnP). |
| Desktop management API | `/local/*` answers only on 127.0.0.1, only with the per-start secret the desktop shell reads from the server's first output line, and CORS only for the app's own origin. |

## Data consistency

- **Single source of truth**: the shop server's database. Phones keep no business data of their own.
- **Duplicate submissions**: every write from the shop app carries an `Idempotency-Key`. A retry after a dropped connection (the app retries
  automatically) returns the first answer instead of running again. That holds even when copies arrive at the same time (`sync.py`).
- **Concurrent changes**: entry state changes are conditional updates (`UPDATE … WHERE status = 'draft'`), so two devices confirming,
  approving or undoing the same entry cannot both win.
- **Live updates**: `GET /api/events` (Server-Sent Events) tells every signed-in device of the business which kind of record changed. Open
  screens on the desktop refresh, or show "Something changed on another device" with a Refresh button if the owner is typing. Events carry no
  record data. Devices re-read through the normal permission-checked routes. After a reconnection a device refreshes once.

## Connectivity

| Situation | Behaviour |
|---|---|
| Same Wi-Fi | Works. The phone tries its last good address first. |
| Computer got a new IP address | The phone asks on the Wi-Fi (UDP 47844, "MUNSHI-DISCOVER <hub id>"). Only this computer answers, and the phone still checks the pinned certificate before using the new address. |
| Port in use | The server takes the next free port and remembers it; discovery reports it. |
| Wi-Fi drops | Writes retry with the same idempotency key. The phone's first screen explains "Cannot reach your shop computer" with Try again. The live stream reconnects with backoff. |
| Computer off, app closed or server crashed | The desktop restarts a crashed server (up to 5 times in 10 minutes, then it asks the owner). Closing the window keeps it running in the tray. |
| Windows firewall | On first start Windows asks whether munshi-hub (the shop server; Python during development) may use the network. Choose Private networks. The Phones page says so. |
| Away from the shop | Not supported yet (see below). |

## Acceptance test

`cloud/tests/test_hub.py` runs the real server with its real TLS listener and drives three phones, each with its own key and pinned trust,
through the required sequence. It covers setup, pairing ×3, all three listed, a business operation from phone 1 reaching the database,
the desktop seeing it, phones 2 and 3 notified, phone 3 dropping off and the others continuing, phone 3 reconnecting without setup, and
phone 2 revoked and locked out of everything while the others work. Further tests cover duplicate and concurrent retries, refused paths,
code expiry, burning and rejection, the management secret and CORS, pause and resume, restarts keeping the server's identity, typed codes
and private-address checks.

It was also checked by hand on 17 November 2026: the real Android app on the emulator paired by typed code over the PC's Wi-Fi address.
The words matched on both screens, the owner allowed it on the desktop's Phones page, and the app opened the shop app through pinned
TLS with its client certificate and signed in. Removing it on the desktop locked it out. A payment recorded on a (simulated) phone appeared
on the desktop's open Money page without a reload.

## Away from the shop Wi-Fi (the relay)

A phone that is already paired reaches the shop computer from any network through the Munshi cloud. The cloud is a byte pipe: TLS runs
end to end between the phone and the shop computer's own listener, so the pinned certificate, the phone's client certificate and every
device check apply unchanged, and the cloud sees only ciphertext (it never logs payloads).

- The shop computer, once linked to the cloud, keeps a control WebSocket to `/v1/relay/hub` (agent credentials, retry 1 s up to 60 s). For
  each phone the cloud asks it to open a stream socket and the computer joins it to its own listener (`hub/relay_client.py`).
- The phone (`RelayTunnel.java`) tries the shop Wi-Fi first; if nothing answers it opens a loopback port tunnelled to `/v1/relay/phone/<hub id>`
  and loads the shop over that. The first screen says "On the shop Wi-Fi", "Over the internet" or "Shop computer is off or offline".
- Pairing is Wi-Fi only: relayed connections look like 127.0.0.1, and a linked computer answers pairing there with `pair_on_wifi` (403).
- Limits: one computer per hub id (a second link gets 409), 32 phone connections per computer, 1 MiB frames, 300 s idle, per-IP rate limit.
  The computer must be on and linked, and the cloud reachable. Throughput is bounded by the cloud server.
- The reverse proxy must pass WebSocket upgrades for `/v1/relay/` (Caddy does by default).

## The installer carries the shop server

An installed Munshi needs no Python. `npx tauri build` (in `apps/desktop`) first runs `scripts/build-hub.ps1`, which freezes the shop server
with PyInstaller into one program, `munshi-hub.exe` (about 19 MB: Python, aiohttp, cryptography, SQLCipher, the time-zone data and the app's
pages, prompts and SQL), and the NSIS installer puts it next to `Munshi.exe` (Tauri's `externalBin`). A release build always starts that
program; only a development build (`scripts/dev-desktop.ps1`, which runs `tauri dev`) runs Python from the source folder. There is no
"remote" mode any more: every installed desktop is a shop server and signs people in through the Munshi server.

Left out of the program: fastembed (the POS agent then uses its built-in hashing embedder, as in development) and the PostgreSQL, Redis, AWS
and Oracle drivers, which only the cloud server uses. Building needs a Python with PyInstaller and the shop server's packages (the
repository's `.venv`; `build-hub.ps1` finds the main checkout's from a git worktree).

## Not built yet

- **The POS link in this mode.** The shop agent (POS reads) still connects to the cloud. Pointing it at the shop server on the same
  computer is the next step. Until then the shop app shows "shop computer offline" for POS figures, while entries, payments, stock
  corrections, team and settings work.
- **Hardware key attestation** for the phone key (the level is reported, not proved), and an optional owner PIN before approving or removing phones.
- **Live updates on the phone's talk screen.** The phone receives the hints; only the desktop console refreshes on them today.
