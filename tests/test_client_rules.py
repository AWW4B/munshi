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
    assert 'if ((m === "signup" || m === "join") && !register) m = "login";' in source          # no route to the form, even by hash
    assert "const extraLinks = !register ? []" in source                                        # the two links are not drawn at all
    assert "const wantSignup = register && wantsSignup();" in source


def test_the_console_login_is_neutral_and_cannot_register():
    login, admin = text(STATIC / "app" / "login.js"), text(STATIC / "admin" / "main.js")
    assert 'console: true, allowedRoles: OPERATOR_ROLES' in admin and 'const OPERATOR_ROLES = ["staff", "admin"]' in admin
    for forbidden in ("This console is for", "Shop owners use the app", "for Munshi staff"):
        assert forbidden not in admin and forbidden not in login, forbidden
    assert "<title>Munshi</title>" in text(STATIC / "admin" / "index.html")
    assert 'isConsole ? t("Wrong username or password.")' in login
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
