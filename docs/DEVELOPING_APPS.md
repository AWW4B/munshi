# Opening, running and previewing the apps

**Munshi Desktop** (Windows, Tauri, `apps/desktop`) is the shop computer. By default it runs the shop's server itself. **Munshi Mobile**
(Android, Capacitor, `apps/mobile`) connects to that computer over the Wi-Fi after pairing. How it works and why: `docs/DESKTOP_HUB.md`.
Both show the same shop web app (`cloud/munshi_cloud/static/app`), served by the shop server.

## Tools
| Tool | Used for |
|---|---|
| **VS Code** | Editing everything: web pages, Python, Rust, Java |
| **Visual Studio Build Tools** | Only the compiler Rust needs. Nothing to open |
| **Android Studio** | Opening `apps/mobile/android`, the emulator, Logcat, building the APK |

## Desktop app
```powershell
cd apps\desktop
npm install            # once per checkout
npx tauri dev
```
1. On the home page open **Settings**, keep **This computer is the shop's server**, and set:
   - Python program: `X:\University\Semester 7\AI Prod\Proj\munshi\.venv\Scripts\python.exe` (a Python with Munshi's packages)
   - Munshi folder: `X:\University\Semester 7\AI Prod\Proj\munshi`
   Then **Save**. The status turns green: "The shop server is running".
2. If Windows asks whether Python may use the network, allow **Private networks** (phones cannot connect otherwise).
3. **Set up your shop** (business name, owner username, password: once).
4. **Open Munshi** to use the shop app. **Phones** to connect phones. The tray icon keeps it running when the window is closed.
5. The server's log is `%APPDATA%\pk.munshi.desktop\shop-server.log`. Its data is in `%APPDATA%\pk.munshi.desktop\hub`.

You do not run `python -m munshi_cloud serve` for this. The desktop starts and stops its own server.

## Mobile app (Android)
1. Android Studio, **Open** `apps\mobile\android`, let Gradle sync (Gradle JDK: 21), press **Run**.
   From a terminal: `$env:JAVA_HOME="$HOME\.jdks\jbr-21.0.11"; .\gradlew.bat assembleDebug` in `apps\mobile\android`.
2. After changing `apps/mobile/www`, run `npx cap sync android` in `apps\mobile`, then Run again.
3. On the phone: **Scan the code on the computer**. On the emulator, which has no real camera, use **Cannot scan? Type the code instead**
   with the address, pairing code and check code that the desktop's Phones page shows under "The phone cannot scan?".
4. Allow the phone on the desktop when the words match. The shop app opens; sign in with the owner's (or a team member's) account.
5. Inspect the WebView: Chrome, `chrome://inspect/#devices`. Native logs: Logcat, filter `Capacitor`.

A real phone must be on the same Wi-Fi as the PC. The emulator reaches the PC's Wi-Fi address directly.

## Tests
`python -m pytest cloud/tests/test_hub.py` runs the shop server with its real TLS listener and three simulated phones (pairing, approval,
client certificates, live updates, retries, revocation).

## Web, as before
`python -m munshi_cloud serve` still runs the service on its own (`/` public site, `/app/` shop app, `/admin/` staff, `/dev/` developers).
