"""Exports the public website as a plain folder you can upload to a static host (Cloudflare Pages, GitHub Pages, Netlify...).

    python scripts/export_static_site.py --api https://api.example.com --console https://api.example.com --out dist/site

--api       where the Munshi service runs. The support form posts there. The service must list the website's own address in
            MUNSHI_SITE_ORIGINS, or browsers will refuse the form.
--console   where the staff console runs (the same address as --api unless you say otherwise). The "Login" button in every page's header
            goes to <console>/admin/. The public site links to nothing else on the service: not the shop app, not the developer portal.
--out       the folder to create (replaced if it exists).

The folder holds only public pages and assets. It contains no data, no keys and no server code; the shop app, the consoles and every
API call stay on the service. A `_headers` file (understood by Cloudflare Pages and Netlify) sets the same security headers the service sends.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cloud"))
STATIC = ROOT / "cloud" / "munshi_cloud" / "static"
SITE = STATIC / "site"


def clean_origin(value: str, name: str) -> str:
    parsed = urlparse(value.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc or parsed.path not in ("", "/") or parsed.query or parsed.fragment or parsed.username:
        sys.exit(f"{name} must be an address like https://api.example.com (no path, no password).")
    return f"{parsed.scheme}://{parsed.netloc}"


def export(out: Path, api: str, console: str) -> list[str]:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    written: list[str] = []

    def put(relative: str, text: str | None = None, source: Path | None = None) -> None:
        target = out / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if source is not None:
            shutil.copyfile(source, target)
        else:
            target.write_text(text or "", encoding="utf-8")
        written.append(relative)

    for lang, prefix in (("en", ""), ("ur", "ur/")):
        for page in sorted((SITE / lang).glob("*.html")):
            text = page.read_text(encoding="utf-8")
            text = text.replace('<form id="support"', f'<form id="support" data-api="{api}"')
            text = text.replace('href="/admin/"', f'href="{console}/admin/"')       # the one Login button, in the header of every page
            put(f"{prefix}{page.name}", text)              # download.html is served at /download by Cloudflare Pages and Netlify
    for asset in sorted(p for p in (SITE / "assets").rglob("*") if p.is_file()):
        put(f"site/assets/{asset.relative_to(SITE / 'assets').as_posix()}", source=asset)
    put("site/releases.json", source=SITE / "releases.json")
    for name in ("tokens.css", "base.css"):
        put(f"common/{name}", source=STATIC / "common" / name)
    for font in sorted((STATIC / "common" / "fonts").iterdir()):
        put(f"common/fonts/{font.name}", source=font)
    put("app/icon.svg", source=STATIC / "app" / "icon.svg")
    from munshi_cloud.site import MOVED                                   # old addresses, the same list the service redirects
    lines = [f"/{old} {new} 301" + chr(10) + f"/ur/{old} " + ("/ur" + new if new != "/" else "/ur/") + " 301" for old, new in MOVED.items()]
    put("_redirects", chr(10).join(lines) + chr(10))
    put("robots.txt", "User-agent: *\nAllow: /\n")
    csp = f"default-src 'self'; img-src 'self' data:; connect-src 'self' {api}; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    put("_headers", f"""/*
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Referrer-Policy: no-referrer
  Permissions-Policy: camera=(), microphone=(), geolocation=()
  Content-Security-Policy: {csp}
/site/releases.json
  Cache-Control: no-cache
/common/*
  Cache-Control: public, max-age=86400
/site/assets/*
  Cache-Control: public, max-age=3600
""")
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api", required=True)
    parser.add_argument("--console", default="")
    parser.add_argument("--out", default="dist/site")
    args = parser.parse_args()
    api = clean_origin(args.api, "--api")
    console = clean_origin(args.console, "--console") if args.console else api
    files = export(Path(args.out), api, console)
    print(f"Wrote {len(files)} files to {args.out}. Upload that folder. Remember to set MUNSHI_SITE_ORIGINS on the service to the website's address.")


if __name__ == "__main__":
    main()
