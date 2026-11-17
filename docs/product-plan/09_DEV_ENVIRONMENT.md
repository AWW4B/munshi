# 09: Development environment and workflows

You were right that a browser port is the wrong way to review desktop and mobile apps. Until now there were no native apps, only one web app at two widths. With Tauri and Capacitor, each interface gets its proper tool.

## 1. Repository layout after the work
```
protocol/                 (unchanged package, version 1.1)
agent/  → core/           Munshi Core (renamed package munshi_core; munshi_agent kept as an import alias for one release)
cloud/                    API + worker + team console (static/console replaces static/admin + static/dev)
apps/desktop/             Tauri 2 project (src-tauri/ Rust glue; ui/ built from shared web code)
apps/mobile/              Capacitor project (android/ native, plugins/munshi-device/ Kotlin plugin)
website/                  Astro site
shared/ui/                design tokens, components, lib, i18n, strings (moved from cloud/munshi_cloud/static/common; the cloud serves a copy)
infra/                    Terraform for AWS (staging, production)
scripts/                  sync-ui, release, sign, local stack helpers
docs/                     including this plan
```

## 2. Tools to install (Windows development machine)
| Tool | Version policy | Used for |
|---|---|---|
| VS Code + extensions: Python, Pylance, rust-analyzer, Tauri, ESLint, Astro, Docker | latest stable | Cloud, Core, desktop shell, website |
| Android Studio (bundles JDK 17+, SDK, emulator) | latest stable | Mobile app, Kotlin plugin, emulator, profiler, Logcat |
| Python | 3.11 (match production) in `.venv` | Cloud and Core |
| Node.js | current LTS | Tauri CLI, Capacitor CLI, Astro |
| Rust | stable via rustup + MSVC Build Tools (Desktop C++ workload) | Tauri |
| WebView2 Runtime | evergreen (preinstalled on Windows 11) | Tauri |
| Docker Desktop | latest | Local PostgreSQL and Redis |
| Git, GitHub CLI | latest | |
| scrcpy (optional) | latest | Mirror a physical Android phone on the PC screen |
| A physical Android phone (Android 10+), USB debugging on | | Key attestation and StrongBox cannot be tested on the emulator |

## 3. Local stack
`docker compose -f infra/local/compose.yml up -d` starts PostgreSQL 16 and Redis. `.env` (development only; `MUNSHI_ENV=development`) points at them. A local fake KMS (`MUNSHI_KMS=local`, a key file in `.dev/`) and a local Device CA are used in development; the cloud refuses to start with `MUNSHI_KMS=local` unless `MUNSHI_ENV=development`.

| Command | What it does |
|---|---|
| `python -m munshi_cloud migrate` | Apply DB migrations |
| `python -m munshi_cloud serve` | API on https://localhost:8443 (self-signed dev cert; mTLS terminated by the app itself in dev mode, emulating the ALB header) |
| `python -m munshi_cloud worker` | Background jobs |
| `python -m munshi_core run --dev` | Core in the foreground against the local cloud |
| `cd apps/desktop && npx tauri dev` | **Opens the real desktop window**, hot-reloads the UI, starts Core as a sidecar |
| `cd apps/mobile && npx cap run android` | Builds and installs on the running emulator or phone |
| `cd website && npm run dev` | Website preview |

## 4. Inspecting each interface
**Desktop (Tauri):**
- `npx tauri dev` opens the actual window. Right-click → Inspect (dev builds only) opens WebView2 DevTools: DOM, console, network (calls to Core on 127.0.0.1), performance.
- Window behaviour (resize, minimize to tray, autostart, close-to-tray) is checked in the real window. Test at 1366×768 (common shop PCs) and 1920×1080, and at 125% and 150% Windows scaling.
- Rust side: logs in the terminal; `RUST_LOG=debug`. Core: `%ProgramData%\Munshi\logs\core.log` (scrubbed), or the terminal in `--dev`.
- Production-like check: `npx tauri build` produces the NSIS installer; install it on a clean Windows VM (Hyper-V "Windows 11 dev environment" image) to test first-run, service install, upgrade and uninstall.

**Mobile (Capacitor, Android):**
- Android Studio → Device Manager → create a Pixel emulator (latest Google Play image). `npx cap run android` installs the app.
- WebView inspection: Chrome on the PC → `chrome://inspect/#devices` → inspect the app's WebView (DOM, console, network, layout at phone size, touch emulation).
- Native: Android Studio Logcat (filter by the package), the Network Inspector for OkHttp calls (mTLS), and the profiler (CPU, memory, energy).
- Permissions: Settings → Apps → Munshi → Permissions (microphone, notifications); `adb shell pm revoke` to test denial paths.
- Network conditions: emulator extended controls (signal, latency); airplane mode on a physical phone.
- Security features (StrongBox, attestation, biometric gate) only on the physical phone; the emulator reports software attestation, which the dev cloud accepts only in `development`.

**Web (team console, website):** a browser, as today; Lighthouse and axe DevTools for performance and accessibility.

## 5. Debugging the whole chain
Correlation id: the client sends `X-Request-Id` (or the cloud creates one). It flows into the relay message to Core, the Core log line, the AI request id and Sentry events. Search one id across all logs. In development, `python -m munshi_cloud trace <id>` prints the stored request with stages (redacted).

## 6. Builds and packaging
| Artifact | Command (CI) | Signing |
|---|---|---|
| Cloud image | `docker build -f cloud/Dockerfile` | Image digest pinned in the deploy |
| Core (frozen) | `pyinstaller core/munshi_core.spec` | Authenticode on `munshi-core.exe`; the update zip Ed25519-signed |
| Desktop installer | `npx tauri build` (NSIS) | Authenticode + Tauri updater signature |
| Android | `./gradlew bundleRelease` (AAB) + `assembleRelease` (APK for the website) | Play App Signing; the upload key in CI secrets |
| Website | `npm run build` → S3 sync | n/a |

## 7. Development vs production configuration
| Setting | Development | Production |
|---|---|---|
| Secrets | `.env` (dev only) | Secrets Manager |
| KMS / Device CA | local fake | AWS KMS |
| mTLS | terminated by the app in dev mode | ALB verify mode |
| Attestation | software allowed | hardware required (unless an entitlement override says otherwise) |
| Sample data | available | demo mode only |
| Logs | DEBUG, console | INFO JSON to CloudWatch, Sentry |
| DevTools in apps | enabled | disabled |

## 8. QA workflow
Automated tests run on every PR (`11` §1). Manual QA per release: a checklist per interface (install/upgrade/uninstall on a clean VM; pairing and revocation on two physical phones; WhatsApp on the test WABA number; RTL and Urdu review by a native speaker), all recorded in the release issue.
