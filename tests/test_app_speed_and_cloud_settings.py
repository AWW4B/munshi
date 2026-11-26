"""Two things seen on a real desktop against the live server: the first screen took ~15 s over a slow link, and the cloud account page showed
'undefined' in settings that only a shop computer has."""

import posixpath
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "cloud" / "munshi_cloud" / "static"
STATIC_IMPORT = re.compile(r"""(?:^|\n)\s*(?:import|export)\s[^;]*?from\s*["']([^"']+)["']|(?:^|\n)\s*import\s*["']([^"']+)["']""")


def static_graph(entry: str) -> set[str]:
    seen, queue = set(), [entry]
    while queue:
        current = queue.pop()
        if current in seen or not (STATIC / current.lstrip("/")).is_file():
            continue
        seen.add(current)
        for a, b in STATIC_IMPORT.findall((STATIC / current.lstrip("/")).read_text(encoding="utf-8")):
            spec = a or b
            target = spec if spec.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(current), spec))
            if target.endswith(".js"):
                queue.append(target)
    return seen


def test_every_module_of_the_first_screen_is_preloaded_so_they_arrive_together_not_one_level_per_round_trip():
    for page, entry in (("app/index.html", "/app/main.js"), ("admin/index.html", "/admin/main.js")):
        html = (STATIC / page).read_text(encoding="utf-8")
        preloaded = set(re.findall(r'<link rel="modulepreload" href="([^"]+)">', html))
        assert preloaded == static_graph(entry), f"{page}: regenerate the modulepreload links (they must match the static imports of {entry})"
        assert html.index("modulepreload") < html.index('<script type="module"'), "the links come first"


def test_the_urdu_text_is_fetched_only_for_urdu_and_the_page_waits_for_it():
    i18n = (STATIC / "common" / "i18n.js").read_text(encoding="utf-8")
    assert 'import { UR } from' not in i18n and 'import("/common/strings-ur.js")' in i18n
    assert "export const langReady = lang === \"ur\" ? loadUrdu() : Promise.resolve();" in i18n
    assert "/common/strings-ur.js" not in static_graph("/app/main.js") and "/common/strings-ur.js" not in static_graph("/admin/main.js")
    for entry in ("app/main.js", "admin/main.js"):
        source = (STATIC / entry).read_text(encoding="utf-8")
        assert "langReady" in source and source.index("await langReady;") < source.rindex("boot();")


def test_the_cloud_account_page_offers_only_what_the_cloud_can_do():
    settings = (STATIC / "app" / "desktop" / "views" / "settings.js").read_text(encoding="utf-8")
    hub = re.findall(r'id: "(\w+)"', settings[settings.index("const HUB_SECTIONS"): settings.index("];", settings.index("const HUB_SECTIONS"))])
    assert hub == ["shop", "team", "data", "plan"]
    assert "const CLOUD_SECTIONS = [HUB_SECTIONS[1], HUB_SECTIONS[3]];" in settings               # team and plan only: no shop data, export or delete on the cloud
    assert "!isCloud && rem" in settings                                                       # and no reminders: they need the shop's books
    assert '!isCloud && block(t("Approval limit")' in settings and 'owner && !isCloud && block(t("Owner PIN")' in settings     # no 'undefined' fields
