"""The public website and its support form."""

import re

import pytest
from conftest import FakeLLM
from harness import make_env  # noqa: F401  (fixture)
from munshi_cloud.api import STORE

PAGES = ["", "download", "help", "privacy", "terms"]


async def get(env, path):
    async with env.http.get(env.url + path) as r:
        return r.status, await r.text(), r.headers


@pytest.fixture
async def site(make_env):
    return await make_env(FakeLLM())


async def test_every_public_page_is_served_in_both_languages_with_the_security_headers(site):
    for prefix, lang, direction in (("", "en", "ltr"), ("/ur", "ur", "rtl")):
        for page in PAGES:
            path = f"{prefix}/{page}" if page else (prefix or "/")
            status, text, headers = await get(site, path)
            assert status == 200, path
            assert f'<html lang="{lang}" dir="{direction}">' in text, path
            assert "<style" not in text and not re.search(r"\sstyle\s*=|\son[a-z]+\s*=|<script(?![^>]*\bsrc=)", text), f"inline code on {path}"
            assert "default-src 'self'" in headers["Content-Security-Policy"] and headers["X-Content-Type-Options"] == "nosniff" and headers["X-Frame-Options"] == "DENY"
            assert "<h1" in text and '<a class="skip"' in text and "<title>" in text


async def test_all_links_between_pages_work_and_the_language_switch_stays_on_the_same_page(site):
    seen = set()
    for start in ("/", "/ur/", "/download", "/help", "/ur/help", "/ur/download"):
        _, text, _ = await get(site, start)
        for href in re.findall(r'href="(/[^"#]*)"', text):
            if href in seen:
                continue
            seen.add(href)
            if href.startswith("/api/"):
                continue
            async with site.http.get(site.url + href, allow_redirects=False) as r:         # fonts and icons are binary: only the status matters here
                assert r.status == 200, f"{start} links to {href} which answered {r.status}"
    assert {"/download", "/ur/download", "/help", "/ur/help", "/admin/", "/privacy", "/terms", "/ur/"} <= seen
    _, en, _ = await get(site, "/help")
    _, ur, _ = await get(site, "/ur/help")
    assert 'href="/ur/help" hreflang="ur"' in en and 'href="/help" hreflang="en"' in ur
    _, ur_home, _ = await get(site, "/ur/")
    assert 'href="/" hreflang="en"' in ur_home


OLD = {"features": "/", "apps": "/", "app-shopapp": "/", "app-desktop": "/download", "app-mobile": "/download#android", "app-connector": "/help#pos", "downloads": "/download",
       "updates": "/download#releases", "docs": "/help", "docs-install": "/download#install", "docs-pair": "/download#pair", "docs-pos": "/help#pos",
       "docs-records": "/help#records", "docs-access": "/help#team", "docs-help": "/help#trouble", "integrations": "/help#pos", "support": "/help#contact"}


async def test_every_old_address_moves_to_where_its_content_lives_now(site):
    for old, new in OLD.items():
        for prefix in ("", "/ur"):
            async with site.http.get(site.url + f"{prefix}/{old}", allow_redirects=False) as r:
                want = prefix + new if new != "/" or not prefix else "/ur/"
                assert r.status == 301 and r.headers["Location"] == want, (prefix, old, r.status, r.headers.get("Location"))
    assert (await get(site, "/downloads/Munshi-Setup.exe"))[0] == 404          # the file route is unchanged


async def test_the_only_way_in_is_one_login_button_to_the_staff_console(site):
    """The public site has exactly one entry point: Login, in every page's header, to /admin/. No sign-in page, and no link to the shop
    app or the developer portal anywhere, in either language."""
    for prefix in ("", "/ur"):
        for page in PAGES:
            path = f"{prefix}/{page}" if page else (prefix or "/")
            _, text, _ = await get(site, path)
            hrefs = re.findall(r'href="([^"]*)"', text)
            logins = re.findall(r'<a class="btn" href="/admin/">([^<]*)</a>', text)
            assert len(logins) == 1 and logins[0] in ("Login", "لاگ اِن"), path
            assert hrefs.count("/admin/") == 1, f"{path}: exactly one link to the console, found {hrefs.count('/admin/')}"
            assert not [h for h in hrefs if h.startswith(("/app/", "/ur/app/", "/dev/", "/team", "/ur/team")) and h != "/app/icon.svg"], path
            assert "/dev/" not in text and "/api/admin" not in text, path
            if not prefix:
                assert 'type="password"' not in text, path        # no sign-in form


async def test_there_is_no_sign_in_page_any_more_and_the_old_address_goes_to_the_console(site):
    for path in ("/team", "/ur/team"):
        async with site.http.get(site.url + path, allow_redirects=False) as r:
            assert r.status == 301 and r.headers["Location"] == "/admin/", path
    from munshi_cloud import site as site_module

    assert "team" not in site_module.PAGES
    folder = site_module.SITE_DIR
    assert not (folder / "en" / "team.html").exists() and not (folder / "ur" / "team.html").exists()


async def test_robots_keeps_the_app_and_consoles_out_of_search_engines(site):
    status, text, headers = await get(site, "/robots.txt")
    assert status == 200 and headers["Content-Type"].startswith("text/plain")
    assert all(f"Disallow: {p}" in text for p in ("/app/", "/admin/", "/dev/", "/api/"))


async def test_assets_and_the_release_list(site):
    assert (await get(site, "/site/assets/site.css"))[0] == 200 and (await get(site, "/site/assets/site.js"))[0] == 200
    status, text, headers = await get(site, "/site/releases.json")
    assert status == 200 and headers["Cache-Control"] == "no-cache" and '"releases"' in text
    assert (await get(site, "/site/assets/../releases.json"))[0] in (200, 404)           # never anything outside the site folder
    assert (await get(site, "/site/assets/..%2f..%2f..%2fstore.py"))[0] == 404


async def test_downloads_are_served_only_from_the_configured_folder_with_safe_names(site, tmp_path, monkeypatch):
    assert (await get(site, "/downloads/Munshi-Setup.exe"))[0] == 404                      # no folder configured: nothing is served
    (tmp_path / "Munshi-Setup.exe").write_bytes(b"installer bytes")
    (tmp_path / "secret.txt").write_text("not a release")
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("outside")
    monkeypatch.setenv("MUNSHI_DOWNLOADS_DIR", str(tmp_path))
    status, text, headers = await get(site, "/downloads/Munshi-Setup.exe")
    assert status == 200 and text == "installer bytes" and "attachment" in headers["Content-Disposition"]
    for bad in ("..%2foutside.txt", "%2e%2e%2foutside.txt", "..\\outside.txt", "nope.exe", ".hidden", "a" * 300):
        assert (await get(site, f"/downloads/{bad}"))[0] == 404, bad


# ------------------------------------------------------------------ the support form
GOOD = {"name": "Ayesha Khan", "contact": "ayesha@example.com", "topic": "problem", "message": "My phone cannot connect to the shop computer since this morning.", "language": "en"}


async def send(env, **over):
    body = {**GOOD, **over}
    async with env.http.post(env.url + "/api/support", json=body) as r:
        return r.status, await r.json()


async def test_a_visitor_can_send_a_request_and_only_staff_can_read_it(site):
    status, body = await send(site)
    assert status == 201 and re.fullmatch(r"SUP-[0-9A-F]{8}", body["reference"])
    row = site.app[STORE]._one("SELECT * FROM support_requests WHERE id = ?", (body["reference"],))
    assert row["name"] == "Ayesha Khan" and row["status"] == "open" and row["topic"] == "problem" and len(row["source_hash"]) == 16 and "127.0.0.1" not in str(row)
    assert (await site.call("GET", "/api/admin/support", token=""))[0] == 401                    # anonymous
    assert (await site.call("GET", "/api/admin/support"))[0] == 403                              # a shop owner is not staff
    site.app[STORE].create_user(None, "ops-s", site.hashed, "staff")
    ops = await site.login("ops-s")
    status, listing = await site.call("GET", "/api/admin/support", token=ops)
    assert status == 200 and listing["counts"] == {"open": 1, "in_progress": 0, "closed": 0} and listing["items"][0]["contact"] == "ayesha@example.com"
    assert "source_hash" not in listing["items"][0]


async def test_what_a_visitor_types_is_never_trusted(site):
    nasty = "<script>alert(1)</script> '); DROP TABLE support_requests;-- \x00\x07 line\nbreak"
    status, body = await send(site, name=nasty[:70], message=nasty * 3)
    assert status == 201
    row = site.app[STORE]._one("SELECT name, message FROM support_requests WHERE id = ?", (body["reference"],))
    assert "\x00" not in row["message"] and "\x07" not in row["message"] and "\n" in row["message"] and "<script>" in row["message"]     # stored as inert text, controls removed
    assert "\n" not in row["name"]
    assert site.app[STORE]._one("SELECT COUNT(*) AS n FROM support_requests")["n"] == 1
    long = await send(site, message="x" * 5000)
    assert long[0] == 201 and len(site.app[STORE]._one("SELECT message FROM support_requests WHERE id = ?", (long[1]["reference"],))["message"]) == 2000


async def test_the_form_explains_what_is_missing(site):
    cases = [({"name": ""}, "name"), ({"name": "   "}, "name"), ({"contact": "not a contact"}, "email address or a phone"), ({"contact": "12"}, "email address or a phone"),
             ({"contact": "a@b"}, "email address or a phone"), ({"topic": "hacking"}, "topic"), ({"message": "short"}, "more")]
    for over, expected in cases:
        status, body = await send(site, **over)
        assert status == 400 and expected in body["error"], (over, body)
    for good_contact in ("someone@shop.pk", "0300-1234567", "+92 300 1234567"):
        assert (await send(site, contact=good_contact))[0] == 201
    assert site.app[STORE]._one("SELECT COUNT(*) AS n FROM support_requests")["n"] == 3
    async with site.http.post(site.url + "/api/support", data=b"{not json") as r:
        assert r.status == 400
    async with site.http.post(site.url + "/api/support", json=["a"]) as r:
        assert r.status == 400


async def test_bots_that_fill_the_hidden_field_get_a_normal_answer_and_nothing_is_stored(site):
    status, body = await send(site, website="http://spam.example")
    assert status == 201 and body["reference"].startswith("SUP-")
    assert site.app[STORE]._one("SELECT COUNT(*) AS n FROM support_requests")["n"] == 0


async def test_one_source_cannot_flood_the_form(site):
    results = [(await send(site))[0] for _ in range(8)]
    assert results == [201] * 5 + [429] * 3
    assert site.app[STORE]._one("SELECT COUNT(*) AS n FROM support_requests")["n"] == 5


async def test_staff_can_triage_requests_and_every_change_is_audited(site):
    ref = (await send(site))[1]["reference"]
    site.app[STORE].create_user(None, "ops-t", site.hashed, "staff")
    ops = await site.login("ops-t")
    assert (await site.call("POST", f"/api/admin/support/{ref}", {"status": "in_progress", "note": "Called back, waiting for the shop to restart the PC"}, token=ops))[0] == 200
    row = site.app[STORE]._one("SELECT status, note, handled_by FROM support_requests WHERE id = ?", (ref,))
    assert row == {"status": "in_progress", "note": "Called back, waiting for the shop to restart the PC", "handled_by": "ops-t"}
    assert (await site.call("POST", f"/api/admin/support/{ref}", {"status": "closed"}, token=ops))[0] == 200
    listing = (await site.call("GET", "/api/admin/support?status=closed", token=ops))[1]
    assert [i["id"] for i in listing["items"]] == [ref] and listing["counts"]["closed"] == 1
    assert (await site.call("POST", f"/api/admin/support/{ref}", {"status": "deleted"}, token=ops))[0] == 400
    assert (await site.call("POST", f"/api/admin/support/{ref}", {}, token=ops))[0] == 400
    assert (await site.call("POST", "/api/admin/support/SUP-00000000", {"status": "closed"}, token=ops))[0] == 404
    assert (await site.call("POST", f"/api/admin/support/{ref}", {"status": "closed"}))[0] == 403                    # shop owners cannot
    actions = [r["action"] for r in site.app[STORE]._all("SELECT action FROM audit_log")]
    assert actions.count("support.update") == 2


# ------------------------------------------------------------------ the website hosted on its own (static host)
async def test_cors_is_open_only_to_listed_site_origins_and_only_for_the_support_form(site, monkeypatch):
    async def request(method, path, origin=None, **kw):
        headers = {"Origin": origin} if origin else {}
        async with site.http.request(method, site.url + path, headers=headers, **kw) as r:
            return r.status, dict(r.headers)

    monkeypatch.delenv("MUNSHI_SITE_ORIGINS", raising=False)
    status, headers = await request("OPTIONS", "/api/support", "https://munshi.pages.dev")
    assert status == 403 and "Access-Control-Allow-Origin" not in headers                       # nothing configured: same-origin only
    monkeypatch.setenv("MUNSHI_SITE_ORIGINS", "https://munshi.pages.dev, https://www.example.com/")
    status, headers = await request("OPTIONS", "/api/support", "https://munshi.pages.dev")
    assert status == 204 and headers["Access-Control-Allow-Origin"] == "https://munshi.pages.dev" and "POST" in headers["Access-Control-Allow-Methods"]
    assert (await request("OPTIONS", "/api/support", "https://evil.example"))[0] == 403
    assert (await request("OPTIONS", "/api/support", "https://munshi.pages.dev.evil.example"))[0] == 403       # exact match, not a prefix
    status, headers = await request("POST", "/api/support", "https://munshi.pages.dev", json=GOOD)
    assert status == 201 and headers["Access-Control-Allow-Origin"] == "https://munshi.pages.dev"
    status, headers = await request("POST", "/api/support", "https://evil.example", json=GOOD)
    assert status == 201 and "Access-Control-Allow-Origin" not in headers                          # the browser would refuse to read it
    for path in ("/api/auth/login", "/api/ask", "/api/admin/support"):
        status, headers = await request("OPTIONS", path, "https://munshi.pages.dev")
        assert "Access-Control-Allow-Origin" not in headers, path                                   # no other endpoint is ever opened to other origins


def test_the_static_export_is_a_complete_data_free_folder(tmp_path):
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("export_static_site", Path(__file__).resolve().parents[2] / "scripts" / "export_static_site.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    out = tmp_path / "site"
    files = module.export(out, "https://api.example.com", "https://console.example.com")
    for needed in ("index.html", "download.html", "help.html", "ur/index.html", "ur/help.html", "_headers", "_redirects", "robots.txt", "site/assets/site.js", "site/assets/site.css",
                   "site/releases.json", "common/tokens.css", "common/base.css", "app/icon.svg"):
        assert needed in files and (out / needed).is_file(), needed
    support = (out / "help.html").read_text(encoding="utf-8")
    assert 'data-api="https://api.example.com"' in support
    assert not (out / "team.html").exists() and not (out / "ur" / "team.html").exists()
    for page in ("index.html", "help.html", "download.html", "ur/index.html", "ur/help.html"):
        text = (out / page).read_text(encoding="utf-8")
        assert text.count('href="https://console.example.com/admin/"') == 1, page                  # the one Login button, on the console's address
        assert 'href="/admin/"' not in text and "console.example.com/app/" not in text and "console.example.com/dev/" not in text, page
    assert "/docs-pair /download#pair 301" in (out / "_redirects").read_text(encoding="utf-8")
    headers = (out / "_headers").read_text(encoding="utf-8")
    assert "connect-src 'self' https://api.example.com" in headers and "frame-ancestors 'none'" in headers and "X-Content-Type-Options: nosniff" in headers
    leaked = [p for p in out.rglob("*") if p.is_file() and p.suffix in {".py", ".sqlite", ".env", ".pem", ".key"}]
    assert not leaked                                                                           # public files only: no code, data or keys
    assert not any(p.suffix == ".js" and "admin" in p.name for p in out.rglob("*.js"))
    for bad in ("api.example.com/path", "ftp://x.example", "https://user:pw@x.example", "not a url"):
        with pytest.raises(SystemExit):
            module.clean_origin(bad, "--api")
