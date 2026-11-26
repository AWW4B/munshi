"""Static guarantees for the frontend: it loads, it is CSP-safe, it never injects markup from data,
every interface string is translated, and the colour tokens stay accessible."""

import re
import shutil
import subprocess
from pathlib import Path

import aiohttp
import pytest
from aiohttp.test_utils import TestServer
from munshi_cloud.app import Settings, create_app

STATIC = Path(__file__).resolve().parents[1] / "cloud" / "munshi_cloud" / "static"
JS = sorted(p for p in STATIC.rglob("*.js") if p.name != "sw.js")
HTML = sorted(STATIC.rglob("*.html"))
CSS = sorted(STATIC.rglob("*.css"))


from munshi_cloud.site import PAGES as SITE_PAGES  # noqa: E402

SITE_ROUTES = {f"/{n}" for n in SITE_PAGES} | {f"/ur/{n}" for n in SITE_PAGES} | {"/ur"}      # public pages the service serves without a file of that name


def url_to_path(spec: str, importer: Path) -> Path:
    if spec.startswith("/"):
        return STATIC / spec.lstrip("/")
    return (importer.parent / spec).resolve()


def test_every_static_import_and_asset_reference_resolves():
    problems = []
    for path in JS:
        source = path.read_text(encoding="utf-8")
        for spec in re.findall(r"""(?:from\s+|import\s*\(\s*)["']([^"'$`]+)["']""", source):
            if spec.startswith(("/", "./", "../")) and not url_to_path(spec, path).is_file():
                problems.append(f"{path.relative_to(STATIC)} imports missing {spec}")
    for path in HTML:
        for ref in re.findall(r"""(?:href|src)=["'](/[^"']+)["']""", path.read_text(encoding="utf-8")):
            ref, _, anchor = ref.partition("#")
            if not url_to_path(ref, path).is_file() and not ref.endswith("/") and ref not in SITE_ROUTES:
                problems.append(f"{path.relative_to(STATIC)} references missing {ref}")
            elif anchor and ref in SITE_ROUTES:       # a link to a section of a site page must land on that section
                lang, name = ("ur", ref[4:]) if ref.startswith("/ur/") else ("en", ref[1:])
                if f'id="{anchor}"' not in (STATIC / "site" / lang / f"{name}.html").read_text(encoding="utf-8"):
                    problems.append(f"{path.relative_to(STATIC)} links to a missing section {ref}#{anchor}")
    for path in CSS:
        for ref in re.findall(r"""url\(["']?(/[^)"']+)""", path.read_text(encoding="utf-8")):
            if not url_to_path(ref, path).is_file():
                problems.append(f"{path.relative_to(STATIC)} references missing {ref}")
    assert not problems, "\n".join(problems)


def test_routed_views_exist():
    for name in ("daybook", "ask", "customers", "money", "stock", "settings", "records"):        # reports live in Today, import in Records
        assert (STATIC / "app" / "desktop" / "views" / f"{name}.js").is_file(), name
    for name in ("overview", "shops", "support", "audit"):
        assert (STATIC / "admin" / "views" / f"{name}.js").is_file(), name
    nav = re.findall(r'id: "(\w+)", label:', (STATIC / "dev" / "main.js").read_text(encoding="utf-8"))
    assert len(nav) == 4, nav
    for name in nav:   # the developer portal (plugin) imports its views by name at runtime, so a typo would only show in a browser
        assert (STATIC / "dev" / "views" / f"{name}.js").is_file(), name


@pytest.mark.parametrize("path", HTML, ids=lambda p: str(p.relative_to(STATIC)))
def test_html_is_content_security_policy_safe(path):
    html = path.read_text(encoding="utf-8")
    assert "<style" not in html, "inline <style> is blocked by the CSP"
    assert not re.search(r"\sstyle\s*=", html), "inline style attributes are blocked by the CSP"
    assert not re.search(r"\son[a-z]+\s*=", html), "inline event handlers are blocked by the CSP"
    assert not re.search(r"<script(?![^>]*\bsrc=)", html), "inline scripts are blocked by the CSP"
    assert "fonts.googleapis.com" not in html and "http://" not in html and "https://" not in html


def test_markup_is_never_built_from_data():
    """Data reaches the page through textContent only. innerHTML is allowed in exactly the two files that parse our own static SVG."""
    allowed = {"lib.js"}
    offenders = []
    for path in JS:
        source = path.read_text(encoding="utf-8")
        for banned in ("innerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            if banned in source and not (banned == "innerHTML" and path.name in allowed):
                offenders.append(f"{path.relative_to(STATIC)}: {banned}")
    assert not offenders, "\n".join(offenders)


def _ui_strings():
    found = set()
    for path in JS:
        if path.name in {"strings-ur.js"}:
            continue
        found.update(m.replace('\\"', '"') for m in re.findall(r'\b(?:t|phrase)\(\s*"((?:[^"\\]|\\.)*)"', path.read_text(encoding="utf-8")))
    found.discard("Some English text")
    return found


def _urdu():
    body = (STATIC / "common" / "strings-ur.js").read_text(encoding="utf-8")
    import json

    return json.loads(body[body.index("{"): body.rindex("}") + 1])


def test_every_interface_string_has_an_urdu_translation():
    missing = sorted(s for s in _ui_strings() if s not in _urdu())
    assert not missing, f"{len(missing)} strings need an Urdu translation, for example: {missing[:8]}"


def test_urdu_translations_keep_their_placeholders():
    placeholders = lambda text: sorted(re.findall(r"\{\w+\}", text))
    bad = [k for k, v in _urdu().items() if placeholders(k) != placeholders(v)]
    assert not bad, bad


def test_colour_tokens_meet_wcag_aa():
    """Every pairing the console uses, in the light theme, the system dark theme and the dark theme chosen in the app."""
    css = (STATIC / "common" / "tokens.css").read_text(encoding="utf-8")
    light, rest = css.split("@media (prefers-color-scheme: dark)")
    system_dark, chosen_dark = rest.split(':root[data-theme="dark"]')

    def tokens(block):        # hex values, with aliases (--ink: var(--text-1)) resolved within the same block or the light base
        raw = dict(re.findall(r"--([\w-]+):\s*([^;]+);", block))
        seen = {**dict(re.findall(r"--([\w-]+):\s*([^;]+);", light)), **raw}
        def value(name, depth=0):
            v = seen.get(name, "").strip()
            alias = re.fullmatch(r"var\(--([\w-]+)\)", v)
            return value(alias.group(1), depth + 1) if alias and depth < 5 else v
        return {k: value(k) for k in seen if re.fullmatch(r"#[0-9a-fA-F]{6}", value(k))}

    def lum(hex_color):
        channels = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    def ratio(a, b):
        hi, lo = sorted((lum(a), lum(b)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)

    pairs = [("ink", "paper"), ("ink", "sunken"), ("ink", "surface"), ("ink-2", "paper"), ("ink-2", "sunken"), ("ink-3", "paper"), ("ink-3", "sunken"), ("ink-3", "surface"),
             ("on-ink", "ink"), ("action-ink", "action-soft"), ("ink", "action-soft"), ("owed", "owed-soft"), ("owed", "paper"), ("owed", "surface"),
             ("alert", "alert-soft"), ("alert", "paper"), ("in", "in-soft"), ("in", "paper"), ("out", "out-soft"), ("out", "paper"), ("ink", "owed-soft"), ("ink", "alert-soft")]
    base = tokens(light)
    assert tokens(system_dark) == tokens(chosen_dark), "the two dark blocks must stay identical"
    for name, theme in (("light", base), ("dark", {**base, **tokens(system_dark)})):
        for fg, bg in pairs:
            assert ratio(theme[fg], theme[bg]) >= 4.5, f"{name}: {fg} on {bg} is {ratio(theme[fg], theme[bg]):.2f}"


def test_motion_respects_reduced_motion_preference():
    assert all("prefers-reduced-motion" in p.read_text(encoding="utf-8") for p in (STATIC / "common" / "base.css", STATIC / "app" / "mobile" / "mobile.css", STATIC / "app" / "desktop" / "desktop.css"))


async def test_server_serves_the_frontend(tmp_path):
    app = create_app(Settings(db_path=str(tmp_path / "cloud.sqlite")))
    server = TestServer(app)
    await server.start_server()
    try:
        async with aiohttp.ClientSession() as http:
            for path in ("/app/", "/admin/", "/common/tokens.css", "/common/lib.js", "/app/main.js", "/app/mobile/talk.js", "/app/desktop/shell.js",
                         "/app/desktop/views/daybook.js", "/admin/main.js", "/admin/views/overview.js", "/app/manifest.json", "/app/sw.js"):
                async with http.get(str(server.make_url(path))) as response:
                    assert response.status == 200, path
            for name, size in (("sourcesans3.woff2", 20_000), ("notonaskharabic.woff2", 60_000), ("notonastaliqurdu.woff2", 150_000)):
                async with http.get(str(server.make_url(f"/common/fonts/{name}"))) as font:
                    # The MIME type comes from the host OS (octet-stream on Windows); browsers load the font either way.
                    assert font.status == 200 and int(font.headers["Content-Length"]) > size, name
            async with http.get(str(server.make_url("/app/"))) as page:
                assert "default-src 'self'" in page.headers["Content-Security-Policy"]
    finally:
        await server.close()


def test_bundled_fonts_ship_with_their_licences():
    fonts = STATIC / "common" / "fonts"
    for name in ("sourcesans3", "notonaskharabic", "notonastaliqurdu"):
        assert (fonts / f"{name}.woff2").read_bytes()[:4] == b"wOF2", name
        assert "SIL Open Font License" in (fonts / f"{name}-OFL.txt").read_text(encoding="utf-8"), name


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_javascript_unit_tests_pass():
    """Formatting (lakh grouping, Urdu digits) and the drawing arithmetic (scales, segments, stamps), run with node --test."""
    root = Path(__file__).resolve().parent / "js"
    result = subprocess.run(["node", "--test", *sorted(str(p) for p in root.glob("*.test.mjs"))], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-2000:]


def test_translated_sentences_are_never_chosen_inside_the_call():
    """t(cond ? "a" : "b") hides both strings from the translation check above; each branch must be its own t("...") or phrase("...")."""
    pattern = re.compile(r"\b(?:t|phrase)\(\s*[A-Za-z_][\w.]*\s*(?:\?|===|!==|>=|<=|>|<)")
    offenders = [f"{p.relative_to(STATIC)}: {m.group(0)}" for p in JS for m in pattern.finditer(p.read_text(encoding="utf-8"))]
    assert not offenders, "\n".join(offenders)


def test_every_method_the_screens_call_on_the_api_client_exists():
    """posUnlink called api.delete for weeks while the client had no delete: the button did nothing but throw."""
    import re
    root = Path(__file__).resolve().parent.parent / "cloud" / "munshi_cloud" / "static"
    client = (root / "common" / "api.js").read_text(encoding="utf-8")
    provided = set(re.findall(r"^\s{4}(?:async\s+)?([a-zA-Z]+)\s*(?::|\(|,)", client[client.index("  return {\n    token"):], re.M))
    used = {}
    for path in root.rglob("*.js"):
        if "qrcode" in path.name:
            continue
        for name in re.findall(r"(?<![\w.])(?:ctx\.)?api\.([a-zA-Z]+)\(", path.read_text(encoding="utf-8")):
            used.setdefault(name, path.name)
    missing = {n: f for n, f in used.items() if n not in provided}
    assert not missing, f"called on the api client but not defined in common/api.js: {missing}"
