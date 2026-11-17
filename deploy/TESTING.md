# Pointing the clients at the server

The server listens on `127.0.0.1:8080` on the VM and there is no domain yet. So every client reaches it the same
way: an SSH tunnel from your own machine.

**None of these clients holds a database password, a wallet or an AI provider key.** They hold a session token and
one address. The wallets exist only in `/etc/munshi/wallets/` on the VM, and only the server process reads them.

---

## The tunnel

On your own machine, in a terminal you leave open:

```bash
ssh -N -L 8080:127.0.0.1:8080 ubuntu@<vm-ip>
```

Check it:

```bash
curl -fsS http://localhost:8080/healthz && echo
```

From here on, `http://localhost:8080` **is** the production server. Everything it serves is reachable there:

| Address | What it is |
|---|---|
| `http://localhost:8080/` | the public site |
| `http://localhost:8080/app/` | the shop portal |
| `http://localhost:8080/admin/` | the operators' console |
| `http://localhost:8080/api/...` | the API the desktop and phone apps call |

## Web portal and admin console

Nothing to configure. Both are served by the same process and call the API with relative paths (`/api/...`), so
they follow whatever address you opened them at. Open `http://localhost:8080/app/` and sign in.

## Desktop (Tauri)

The desktop runs in one of two modes, and only the second one talks to this server:

- **This computer is the shop's server** — the normal mode for a shopkeeper. The shop's data lives on their PC and
  the desktop runs the shop server itself.
- **Use a Munshi service elsewhere** — what you want for testing the cloud.

With the tunnel up: open the desktop, expand **Settings**, choose *Use a Munshi service elsewhere*, and enter:

```
http://localhost:8080
```

Plain `http` is accepted for `localhost` and nothing else, which is exactly the tunnel case. Any other host must be
`https`.

To ship a build that already points at the real service, bake the address in at compile time:

```bash
MUNSHI_CLOUD_URL=https://api.<your-domain> npx tauri build
```

That only sets the default. An owner can still change it in Settings, and a saved setting wins.

## Android (Capacitor)

On an emulator the host machine is `10.0.2.2`, so the tunnel on your machine is reachable at
`http://10.0.2.2:8080`. On a real phone on the same Wi-Fi, use your machine's LAN address instead and add
`-L 0.0.0.0:8080:127.0.0.1:8080` to the `ssh` command so the tunnel accepts connections from the phone.

In the app's first screen, under the service address, enter:

```
http://10.0.2.2:8080
```

The development `capacitor.config.json` already allows `10.0.2.2`, `localhost` and `127.0.0.1` over cleartext,
which is what makes this work.

**For a release build, use `capacitor.config.prod.json` instead** — it turns cleartext off and allows only the real
host. Put your host in it first:

```bash
cd apps/mobile
cp capacitor.config.json capacitor.config.dev.json
cp capacitor.config.prod.json capacitor.config.json
# edit capacitor.config.json: replace api.example.com
npx cap sync android
cd android && ./gradlew assembleRelease
```

A release build will not talk to `localhost` or `10.0.2.2` at all. That is the point.

## The shop agent

The agent runs on the shop's own computer and connects out to the service. It takes the address when it enrols and
keeps it in its own configuration, so there is nothing to set in the environment:

```bash
python -m munshi_agent enroll --cloud http://localhost:8080 --code <enrollment code> --db <path to the POS database>
python -m munshi_agent status        # prints the address it will use
python -m munshi_agent run
```

Re-run `enroll` with a different `--cloud` to move it to another address.

---

## What to check once you are connected

1. `GET /healthz` answers.
2. Sign in at `/app/` with an account you created, and sign out again.
3. Open `/admin/` and confirm the usage and audit pages show your sign-in.
4. Ask the assistant one question, and confirm a row appears in usage — that proves the Logs database is wired.
5. Stop the Logs database from the Oracle console for a minute and sign in again. Signing in must still work, and
   `doctor` must say why usage stopped. That is the one behaviour worth proving deliberately: a logs outage is not
   an outage.
