"""Product rules about which client shows what: the public site's one Login button, the neutral console login, registration only in the
desktop app, and a phone that can only log in. The behaviour is also checked in node (tests/js/client.test.mjs, login-gate.test.mjs)."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "cloud" / "munshi_cloud" / "static"
APPS = ROOT / "apps"


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_registration_in_the_shared_login_is_gated_on_the_desktop_runtime():
    source = text(STATIC / "app" / "login.js")
    assert 'import { canRegister } from "/common/client.js"' in source
    assert "const register = !isConsole && canRegister();" in source
    assert 'if (m === "signup" && !register) m = "login";' in source                            # no route to the form, even by hash
    assert "const extraLinks = !register ? []" in source                                        # the button is not drawn at all
    assert 'class: "btn btn-secondary btn-lg", type: "button", onclick: () => setMode("signup")' in source      # on desktop it is a real button, not a faint link
    assert "const wantSignup = register && wantsSignup();" in source


def test_the_console_login_is_neutral_and_cannot_register():
    login, admin, console = text(STATIC / "app" / "login.js"), text(STATIC / "admin" / "main.js"), text(STATIC / "admin" / "console.js")
    assert 'title: "Munshi", login: (u, p) => api.login(u, p, { allowedRoles: OPERATOR_ROLES })' in admin and 'const OPERATOR_ROLES = ["staff", "admin"]' in admin
    for forbidden in ("This console is for", "Shop owners use the app", "for Munshi staff", "For Munshi staff", "Staff console\", note"):
        assert forbidden not in admin and forbidden not in login, forbidden
    assert "<title>Munshi</title>" in text(STATIC / "admin" / "index.html")
    assert 'isConsole ? t("Wrong username or password.")' in login and 'err.status === 401 ? "Wrong username or password."' in console
    assert "signup" not in admin.lower() and "register" not in admin.lower()


def test_the_phone_app_has_no_signup_button_page_or_route():
    for path in list((APPS / "mobile" / "www").glob("*")):
        if path.suffix in {".html", ".js"}:
            body = text(path).lower()
            assert "signup" not in body and "sign up" not in body and "create account" not in body and "create a new shop account" not in body, path.name
    for name in ("capacitor.config.json", "capacitor.config.prod.json"):
        config = json.loads(re.sub(r'^\s*"_comment":\s*\[.*?\],\s*$', "", text(APPS / "mobile" / name), flags=re.S | re.M))
        assert config["android"]["appendUserAgent"].startswith("MunshiMobile/"), name         # so the shared UI can tell it is in the phone app


def test_the_signup_endpoint_is_named_only_where_the_ui_draws_it():
    users = [p.relative_to(STATIC).as_posix() for p in STATIC.rglob("*.js") if "/api/auth/signup" in text(p) and p.name != "client.js"]       # client.js only mentions it, in a comment
    assert users == ["app/login.js"], users


def test_the_shop_app_sends_operators_away_without_a_link_to_the_consoles():
    main = text(STATIC / "app" / "main.js")
    assert 'return showLogin(t("That username or password is not right."))' in main
    for path in list((STATIC / "app").rglob("*.js")) + list((STATIC / "app").rglob("*.html")):
        body = text(path)
        assert 'href="/admin' not in body and 'href="/dev' not in body and "/dev/" not in body.replace("/dev/null", ""), path.name


# ---------------------------------------------------------------------------- the first screen of each native app
def test_the_desktop_first_page_has_nothing_to_configure_and_opens_munshi_straight_away():
    page, script = text(APPS / "desktop" / "ui" / "index.html"), text(APPS / "desktop" / "ui" / "launcher.js")
    for forbidden in ('name="mode"', 'id="python"', 'id="agent"', 'id="cloud"', "<input", "Settings", "Python", "Munshi folder", "Shop data",
                      "Address of the Munshi", "somewhere else", "shop's server", "Register new account"):
        assert forbidden not in page, forbidden
    assert 'invoke("open_shop", { page: null })' in script and "openMunshi();" in script       # it opens the shared login and signup by itself
    assert "fetch(" not in script and "/api/auth/signup" not in script                         # the launcher cannot reach the server (its CSP forbids it); the web UI does
    assert not (APPS / "desktop" / "ui" / "developer.html").exists() and not (APPS / "desktop" / "ui" / "tables.html").exists()


def test_every_installed_desktop_runs_the_shop_server_it_ships():
    """An installed build fell back to "remote" mode (the cloud's /app/, which holds no shop data) whenever no developer Python was set, so a
    shop owner could not pair a phone. The installer now carries the shop server as a program of its own, and the app always starts it."""
    rust = text(APPS / "desktop" / "src-tauri" / "src" / "main.rs")
    conf = json.loads(text(APPS / "desktop" / "src-tauri" / "tauri.conf.json"))
    assert 'const DEFAULT_CLOUD_URL: &str = "https://munshi-api-fast.duckdns.org";' in rust
    assert '"remote"' not in rust and "fn mode(" not in rust and "settings.cloud_url" not in rust
    assert 'with_file_name("munshi-hub.exe")' in rust and "if cfg!(debug_assertions) {" in rust          # Python runs it only in a development build
    assert conf["bundle"]["externalBin"] == ["binaries/munshi-hub"] and "scripts/build-hub.ps1" in conf["build"]["beforeBuildCommand"]


def test_the_phone_first_page_has_a_login_button_and_no_address_to_type():
    page, script = text(APPS / "mobile" / "www" / "index.html"), text(APPS / "mobile" / "www" / "launcher.js")
    assert 'id="login"' in page and "Log in to your Munshi account." in page
    for forbidden in ('id="cloud"', 'id="open-cloud"', "service address", "10.0.2.2", "app.example.com"):
        assert forbidden not in page, forbidden
    assert 'const CLOUD = "https://munshi-api-fast.duckdns.org";' in script
    assert '$("login").addEventListener("click", () => { location.href = `${CLOUD}/app/`; });' in script
    assert "cleanOrigin" not in script and "localStorage" not in script
    for name in ("capacitor.config.json", "capacitor.config.prod.json"):
        config = json.loads(re.sub(r'^\s*"_comment":\s*\[.*?\],\s*$', "", text(APPS / "mobile" / name), flags=re.S | re.M))
        assert "munshi-api-fast.duckdns.org" in config["server"]["allowNavigation"], name


def test_there_is_no_invitation_code_on_any_sign_in_screen_and_no_way_to_hand_one_out():
    login, settings = text(STATIC / "app" / "login.js"), text(STATIC / "app" / "desktop" / "views" / "settings.js")
    assert "invitation" not in login.lower() and "joinForm" not in login and "/api/team/join" not in login
    assert "I have an invitation code" not in login and "Invite someone" not in settings and "showInviteCode" not in settings
    assert "invite(" not in text(STATIC / "common" / "data.js")


# ---------------------------------------------------------------------------- quick login (the QR code from the computer to the phone)
def test_the_sign_in_screen_trades_a_quick_login_code_for_a_session_and_never_on_the_console():
    login = text(STATIC / "app" / "login.js")
    assert 'api.post("/api/auth/link/claim", { code })' in login and "api.token.set(res.token);" in login
    assert "isConsole ? null :" in login                                                       # the staff console never takes a code
    assert "#\/q\/([A-Za-z0-9_-]{20,80})" in login                                              # the code is in the part after '#', which no server ever sees
    assert "history.replaceState(null" in login                                                # and it is wiped from the address bar before anything else


def test_the_computer_shows_a_fresh_qr_code_with_a_countdown():
    settings, qr = text(STATIC / "app" / "desktop" / "views" / "settings.js"), text(STATIC / "common" / "qr.js")
    assert 'data.createLoginLink()' in settings and "qrSvg(`${location.origin}/app/#/q/${code}`)" in settings
    assert 't("Show QR code")' in settings and 't("New code")' in settings and 't("Expires in {time}.", ' in settings
    assert 'script.src = "/common/qrcode.js"' in qr and (STATIC / "common" / "qrcode.js").is_file()
    assert "innerHTML" not in qr                                                               # drawn as SVG elements only


def test_the_phone_follows_only_the_built_in_address_when_it_scans_a_quick_login_code():
    script, page = text(APPS / "mobile" / "www" / "launcher.js"), text(APPS / "mobile" / "www" / "index.html")
    assert "if (text.startsWith(`${CLOUD}/app/#/q/`)) { location.href = text; return; }" in script
    assert "Show QR code" in page and 'id="scan"' in page and 'id="manual"' not in page and "m-address" not in script


def test_a_saved_service_address_from_the_old_launcher_can_no_longer_override_the_built_in_one():
    """settings.json written by the old launcher said http://127.0.0.1:8080 (an SSH tunnel that was gone). The app kept using it, and the window
    showed a cached copy of an old page from that address instead of the service."""
    rust = text(APPS / "desktop" / "src-tauri" / "src" / "main.rs")
    saved = rust[rust.index("struct Settings {"):rust.index("}", rust.index("struct Settings {"))]
    assert "cloud_url" not in saved and "mode" not in saved                                       # settings.json holds no address at all
    assert 'std::env::var("MUNSHI_CLOUD_URL")' in rust and "BUILD_CLOUD_URL.map(str::to_string)" in rust   # developers can still point a run elsewhere
    assert "if valid_cloud_url(&url) { url } else { DEFAULT_CLOUD_URL.to_string() }" in rust      # but never at plain http on another computer


# ---------------------------------------------------------------------------- 'offline' on the shop computer is not the internet
def test_on_the_shop_computer_offline_means_no_pos_not_no_internet():
    """The desktop app IS the shop computer. 'Your shop computer is offline ... connected to the internet' there sent the owner looking for
    a network fault when the real state was that no POS data had been connected yet."""
    state = text(STATIC / "common" / "shopstate.js")
    assert 'export const onShopPc = () => clientKind() === "desktop";' in state
    assert 't("POS not connected")' in state and 't("Shop computer offline")' in state                     # the phone and browser keep the old wording
    shell, ui = text(STATIC / "app" / "desktop" / "shell.js"), text(STATIC / "app" / "desktop" / "ui.js")
    for source in (shell, ui):
        assert 't("Your shop computer is offline' not in source and 't("Shop computer offline")' not in source
    assert 'onShopPc() ? [t("Connect POS"), () => go("data")]' in shell                           # and the banner leads to where it is fixed
    answer = text(STATIC / "common" / "answer.js")
    assert 'case 503: return onShopPc()' in answer and 't("Your POS is not connected")' in answer


def test_the_desktop_first_page_waits_for_the_shop_server_instead_of_blaming_the_internet():
    script = text(APPS / "desktop" / "ui" / "launcher.js")
    assert "for (let attempt = 0; attempt < 30; attempt++)" in script and "await pause(2000);" in script
    assert "internet" not in script                                                                         # it reports what went wrong, not a guess
    assert 'String(last?.message || last || "It did not start.")' in script
