"""Release a version of Universal POS System: code, apps, downloads, website and notes, in one run.

    python tools/release.py plan 0.7.0          show every step; change nothing
    python tools/release.py 0.7.0 --yes         release it
    python tools/release.py 0.7.0 --yes --from publish      carry on after a failed step
    python tools/release.py site                rebuild the website's version data and guide from the code
    python tools/release.py check               self-check

Before a release: commit your work, and describe it under "## Unreleased" in CHANGELOG.md.
Only the newest version's files are kept (downloads, installers, 2 server backups); every version keeps its
tag, release page, notes and CHANGELOG entry.
"""
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOWNLOADS = "AWW4B/universal-pos-downloads"
SITE = os.environ.get("UPOS_SITE", "https://munshipos.duckdns.org")
SERVER = os.environ.get("UPOS_SERVER", "ubuntu@137.23.39.255")
KEY = os.environ.get("UPOS_SSH_KEY", str(Path.home() / "Documents" / "ssh-key-2026-11-17.key"))
ANDROID_HOME = os.environ.get("ANDROID_HOME", "X:/IDES/Andriod temp")
JAVA_HOME = os.environ.get("JAVA_HOME", str(Path.home() / ".jdks" / "jbr-21.0.11"))
KEEP_BACKUPS = 2
MODULES = ("universapos", "pos-ai", "pos-agent", "desktop-app", "mobile-app", "cloud", "deploy")
STEPS = ("check", "version", "build", "site", "commit", "publish", "deploy", "prune", "verify")

CHANGELOG = ROOT / "CHANGELOG.md"
TAURI = ROOT / "desktop-app/src-tauri/tauri.conf.json"
APP_MAP = ROOT / "universapos/app/app_map.py"
GRADLE = ROOT / "mobile-app/android/app/build.gradle"
SITE_DATA = ROOT / "universapos/frontend/src/data/site.json"
BUNDLE = ROOT / "desktop-app/src-tauri/target/release/bundle/nsis"
APK = ROOT / "mobile-app/android/app/build/outputs/apk/release/app-release.apk"
OUT = Path(tempfile.gettempdir()) / "upos-release"
FILES = ("UniversalPOS-setup.exe", "UniversalPOS.apk")

DRY = False


class Stop(SystemExit):
    pass


def run(*command, cwd=ROOT, env=None, capture=False, check=True, changes=True):
    shown = " ".join(str(c) for c in command)
    print(f"  $ {shown}" if len(shown) < 200 else f"  $ {shown[:197]}...")
    if DRY and changes:
        return ""
    done = subprocess.run([str(c) for c in command], cwd=cwd, env={**os.environ, **(env or {})},
                          capture_output=capture, text=True, encoding="utf-8", errors="replace")
    if check and done.returncode:
        raise Stop(f"Failed ({done.returncode}): {shown}\n{(done.stderr or '')[-1500:]}")
    return (done.stdout or "").strip()


def tool(name: str) -> str:
    """Full path, so Windows does not pick another program of the same name (bash would be WSL's)."""
    if name == "bash":
        git = shutil.which("git")
        beside = Path(git).parents[1] / "bin" / "bash.exe" if git else None
        if beside and beside.is_file():
            return str(beside)
    found = shutil.which(name)
    if not found:
        raise Stop(f"{name} is not installed or not on PATH.")
    return found


def read(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def write(path: Path, text: str):
    print(f"  write {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
    if not DRY:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))


# ---------------------------------------------------------------- notes and versions
def history(text: str) -> list:
    """[{version, date, notes}] from CHANGELOG.md, newest first; "Unreleased" has no date."""
    out = []
    for block in re.split(r"(?m)^## ", text.replace("\r\n", "\n"))[1:]:
        head, _, body = block.partition("\n")
        version, _, date = head.partition(" - ")
        notes = [line[2:].strip() for line in body.split("\n") if line.startswith("- ")]
        for line in body.split("\n"):
            if line.startswith("  ") and notes:  # a note wrapped over two lines
                notes[-1] += " " + line.strip() if line.strip() not in notes[-1] else ""
        out.append({"version": version.strip(), "date": date.strip(), "notes": notes})
    return out


def number(version: str) -> tuple:
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise Stop("A version looks like 1.2.3.")
    return tuple(int(x) for x in version.split("."))


def current() -> str:
    return json.loads(read(TAURI))["version"]


def release_notes(text: str, version: str, today: str) -> str:
    """CHANGELOG with the unreleased notes filed under this version."""
    entries = history(text)
    if any(e["version"] == version for e in entries):
        return text  # already filed: a resumed release
    waiting = next((e for e in entries if e["version"] == "Unreleased"), None)
    if not waiting or not waiting["notes"]:
        raise Stop('Describe this release as "- " lines under "## Unreleased" in CHANGELOG.md.')
    nl = "\r\n" if "\r\n" in text else "\n"
    return text.replace("## Unreleased", f"## Unreleased{nl}{nl}## {version} - {today}", 1)


def set_version(tauri: str, app_map: str, gradle: str, version: str) -> tuple:
    old = json.loads(tauri)["version"]
    code = int(re.search(r"versionCode (\d+)", gradle)[1])
    if old != version:
        code += 1
    return (tauri.replace(f'"version": "{old}"', f'"version": "{version}"', 1),
            re.sub(r'(?m)^APP_VERSION = "[\d.]+"', f'APP_VERSION = "{version}"', app_map),
            re.sub(r'versionName "[^"]*"', f'versionName "{version}"', re.sub(r"versionCode \d+", f"versionCode {code}", gradle)))


# ---------------------------------------------------------------- steps
def step_check(version: str):
    if number(version) < number(current()):
        raise Stop(f"{version} is older than the current {current()}.")
    dirty = run(tool("git"), "status", "--porcelain", "--untracked-files=normal", capture=True, changes=False)
    ours = {"CHANGELOG.md"}
    paths = [(line, line.split(maxsplit=1)[-1]) for line in dirty.splitlines()]
    left = [line for line, path in paths if path not in ours and not path.startswith((".claude", ".impeccable"))]
    if left and not DRY:
        raise Stop("Commit your work first, so the release holds only committed code:\n" + "\n".join(left[:15]))
    if run(tool("git"), "branch", "--show-current", capture=True, changes=False) != "main" and not DRY:
        raise Stop("Release from the main branch.")
    release_notes(read(CHANGELOG), version, "today")
    for name in ("gh", "npm", "npx", "ssh", "scp", "bash"):
        tool(name)
    if not Path(KEY).is_file() and not DRY:
        raise Stop(f"Server key not found: {KEY} (set UPOS_SSH_KEY).")
    if not Path(ANDROID_HOME).is_dir() and not DRY:
        raise Stop(f"Android SDK not found: {ANDROID_HOME} (set ANDROID_HOME).")
    python = ROOT / "universapos/.venv/Scripts/python.exe"
    run(python, "-m", "app.agent_tools", cwd=ROOT / "universapos", env={"PYTHONIOENCODING": "utf-8"}, capture=True, changes=False)


def step_version(version: str):
    write(CHANGELOG, release_notes(read(CHANGELOG), version, dt.date.today().isoformat()))
    for path, text in zip((TAURI, APP_MAP, GRADLE), set_version(read(TAURI), read(APP_MAP), read(GRADLE), version)):
        write(path, text)
    run(ROOT / "universapos/.venv/Scripts/python.exe", "-m", "app.check_map", cwd=ROOT / "universapos",
        env={"PYTHONIOENCODING": "utf-8"})


def step_build(version: str):
    if os.name == "nt":  # a running copy locks the files being rebuilt
        run("powershell", "-NoProfile", "-Command",
            f"Get-Process app,shop-server -ErrorAction SilentlyContinue | Where-Object {{ $_.Path -like '{ROOT}*' }} | Stop-Process -Force",
            check=False)
    run(tool("bash"), "universapos/build-server.sh")
    run(tool("npx"), "tauri", "build", cwd=ROOT / "desktop-app")
    run(tool("npx"), "cap", "sync", "android", cwd=ROOT / "mobile-app")
    android = ROOT / "mobile-app/android"
    run(android / ("gradlew.bat" if os.name == "nt" else "gradlew"), "assembleRelease", "-q", cwd=android,
        env={"ANDROID_HOME": ANDROID_HOME, "JAVA_HOME": JAVA_HOME})
    installer = BUNDLE / f"Universal POS System_{version}_x64-setup.exe"
    if DRY:
        return
    OUT.mkdir(exist_ok=True)
    for source, name in ((installer, FILES[0]), (APK, FILES[1])):
        if not source.is_file():
            raise Stop(f"The build did not produce {source}")
        shutil.copyfile(source, OUT / name)
    sums = "".join(f"{hashlib.sha256((OUT / n).read_bytes()).hexdigest()}  {n}\n" for n in FILES)
    (OUT / "SHA256SUMS.txt").write_bytes(sums.encode())


def guide() -> list:
    """The public guide, written from the same map the assistant uses, so it cannot fall behind the app."""
    sys.path.insert(0, str(ROOT / "universapos"))
    from app.app_map import SCREENS, TASKS

    areas: dict = {}
    for screen in SCREENS:
        tasks = [{"title": t["title"], "steps": [s[1] for s in t["steps"]]} for t in TASKS if t["path"] == screen["path"]]
        areas.setdefault(screen["area"], []).append(
            {"screen": screen["name"], "what": screen["what"], "who": "owner only" if "cashier" not in screen["roles"] and "manager" not in screen["roles"]
             else "owner and manager" if "cashier" not in screen["roles"] else "everyone", "tasks": tasks})
    return [{"area": area, "screens": screens} for area, screens in areas.items()]


def step_site(version: str | None = None):
    """Version, dates, sizes, checksums, history and guide shown on the website."""
    version = version or current()
    old = json.loads(read(SITE_DATA)) if SITE_DATA.is_file() else {}
    past = [e for e in history(read(CHANGELOG)) if e["version"] != "Unreleased"]
    files = {n: {"mb": round((OUT / n).stat().st_size / 1e6, 1), "sha256": hashlib.sha256((OUT / n).read_bytes()).hexdigest()}
             for n in FILES if (OUT / n).is_file()}
    if old.get("version") == version and not files:
        files = old.get("files", {})
    released = next((e["date"] for e in past if e["version"] == version), "")
    data = {"version": version, "date": released, "files": files, "history": past, "guide": guide()}
    write(SITE_DATA, json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    run(tool("npm"), "run", "build", cwd=ROOT / "universapos/frontend")


def step_commit(version: str):
    git = tool("git")
    run(git, "add", "CHANGELOG.md", TAURI, APP_MAP, GRADLE, SITE_DATA)
    if DRY or subprocess.run([git, "diff", "--cached", "--quiet"], cwd=ROOT).returncode:
        run(git, "commit", "-q", "-m", f"Universal POS System {version}")
    run(sys.executable, "tools/modules.py", "sync")
    run(git, "push", "origin", "main", *MODULES)


def notes_for(version: str) -> str:
    entry = next((e for e in history(read(CHANGELOG)) if e["version"] == version), {"notes": []})
    return (f"**New in {version}:**\n" + "".join(f"- {n}\n" for n in entry["notes"])
            + "\n**Windows computer:** `UniversalPOS-setup.exe` (Windows 10 version 1809 or later, or Windows 11, 64-bit).\n"
            "**Android phone:** `UniversalPOS.apk` (Android 7 or newer).\n\nBack up your shop before updating.\n")


def step_publish(version: str):
    gh, tag = tool("gh"), f"v{version}"
    assets = [OUT / n for n in (*FILES, "SHA256SUMS.txt")]
    if not DRY and not all(a.is_file() for a in assets):
        raise Stop("Built files are missing: run again with --from build.")
    OUT.mkdir(exist_ok=True)
    notes = OUT / "notes.md"
    if not DRY:
        notes.write_text(notes_for(version), encoding="utf-8")
    # a hidden draft first, one file at a time with retries (slow lines time out), published only when complete
    if DRY or subprocess.run([gh, "release", "view", tag, "-R", DOWNLOADS], capture_output=True).returncode:
        run(gh, "release", "create", tag, "-R", DOWNLOADS, "--draft", "--title", f"Universal POS System {version}",
            "--notes-file", notes)
    for asset in assets:
        for attempt in range(1, 6):
            try:
                run(gh, "release", "upload", tag, "-R", DOWNLOADS, "--clobber", asset)
                break
            except Stop:
                if attempt == 5:
                    raise
                print(f"  upload failed, trying again ({attempt + 1} of 5)")
                time.sleep(10 * attempt)
    run(gh, "release", "edit", tag, "-R", DOWNLOADS, "--draft=false", "--latest")


def ssh(command: str, capture=False, changes=True):
    return run(tool("ssh"), "-i", KEY, SERVER, command, capture=capture, changes=changes)


def step_deploy(version: str):
    run(tool("bash"), "-c", "bash deploy/pack.sh && tar --force-local -czf deploy/cloud.tar.gz cloud/*.py cloud/platform.* "
        "cloud/requirements.txt deploy/cloud-install.sh deploy/web-address.sh deploy/upos-cloud.service")
    run(tool("scp"), "-q", "-i", KEY, "deploy/universapos.tar.gz", "deploy/cloud.tar.gz", f"{SERVER}:/tmp/")
    ssh(f"set -e; sudo tar --exclude=venv --exclude=.venv -czf ~/before-{version}.tar.gz -C / opt/upos-cloud/service.py opt/upos-cloud/store.py "
        "opt/upos-cloud/platform.js opt/upos-cloud/platform.html opt/universapos 2>/dev/null || true; "
        "rm -rf /tmp/upc /tmp/up; mkdir /tmp/upc /tmp/up; tar -xzf /tmp/cloud.tar.gz -C /tmp/upc; "
        "sudo bash /tmp/upc/deploy/cloud-install.sh; tar -xzf /tmp/universapos.tar.gz -C /tmp/up; "
        "sudo bash /tmp/up/deploy/install.sh; rm -rf /tmp/upc /tmp/up /tmp/cloud.tar.gz /tmp/universapos.tar.gz")


def older(tags: list, keep: str) -> list:
    return [t for t in tags if re.fullmatch(r"v\d+\.\d+\.\d+", t) and number(t[1:]) < number(keep)]


def step_prune(version: str):
    """Old files go; tags, release pages and notes stay. Runs only after the new files are published."""
    gh = tool("gh")
    tags = [r["tagName"] for r in json.loads(run(gh, "release", "list", "-R", DOWNLOADS, "-L", "100", "--json", "tagName",
                                                 capture=True, changes=False) or "[]")]
    if not DRY and f"v{version}" not in tags:
        raise Stop("The new release is not published, so nothing old is removed.")
    for tag in older(tags, version):
        view = json.loads(run(gh, "release", "view", tag, "-R", DOWNLOADS, "--json", "assets,body", capture=True, changes=False))
        for asset in view["assets"]:
            run(gh, "release", "delete-asset", tag, asset["name"], "-R", DOWNLOADS, "-y")
        if view["assets"]:
            body = view["body"].rstrip() + f"\n\n_The files of this version were removed to save space. Download the latest version from {SITE}/download._\n"
            run(gh, "release", "edit", tag, "-R", DOWNLOADS, "--notes", body)
    for old in BUNDLE.glob("*-setup.exe"):
        if f"_{version}_" not in old.name:
            print(f"  remove {old.name}")
            if not DRY:
                old.unlink()
    ssh(f"cd ~ && ls -1t before-*.tar.gz 2>/dev/null | tail -n +{KEEP_BACKUPS + 1} | xargs -r sudo rm -f")


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "upos-release"}), timeout=120) as reply:
        return reply.read()


def step_verify(version: str):
    if DRY:
        print(f"  check {SITE} and the latest download")
        return
    for path in ("/cloud/health", "/download", "/guides", "/cloud/platform"):
        fetch(SITE + path)
        print(f"  ok {SITE}{path}")
    # GitHub's own checksum of each stored file: no large download that a slow line could cut off
    latest = json.loads(run(tool("gh"), "api", f"repos/{DOWNLOADS}/releases/latest", capture=True, changes=False))
    if latest["tag_name"] != f"v{version}":
        raise Stop(f"The latest download is {latest['tag_name']}, not v{version}.")
    stored = {a["name"]: str(a.get("digest") or "").removeprefix("sha256:") for a in latest["assets"]}
    for name in FILES:
        if (OUT / name).is_file() and stored.get(name) != hashlib.sha256((OUT / name).read_bytes()).hexdigest():
            raise Stop(f"The published {name} is missing or is not the one just built.")
        print(f"  ok {name}")
    print("  " + ssh("systemctl is-active universapos upos-cloud caddy | tr '\\n' ' '", capture=True, changes=False))


def release(version: str, start: str):
    for name in STEPS[STEPS.index(start):]:
        print(f"== {name}")
        globals()[f"step_{name}"](version)
    print(f"{'Planned' if DRY else 'Released'} {version}." + ("" if DRY else " Add the next changes under Unreleased in CHANGELOG.md."))


def check():
    log = "# Changes\n\n## Unreleased\n- one\n- two\n\n## 0.1.0 - 2026-01-01\n- old\n"
    filed = release_notes(log, "0.2.0", "2026-02-01")
    assert [(e["version"], e["notes"]) for e in history(filed)] == [("Unreleased", []), ("0.2.0", ["one", "two"]), ("0.1.0", ["old"])]
    assert release_notes(filed, "0.2.0", "later") == filed
    try:
        release_notes(filed, "0.3.0", "x")
        raise AssertionError("an empty release must stop")
    except Stop:
        pass
    tauri, app_map, gradle = set_version('{"version": "0.1.0"}', 'APP_VERSION = "0.1.0"  # x\n', 'versionCode 3\nversionName "0.1.0"\n', "0.2.0")
    assert '"0.2.0"' in tauri and 'APP_VERSION = "0.2.0"' in app_map and "versionCode 4" in gradle and 'versionName "0.2.0"' in gradle
    assert "versionCode 4" in set_version(tauri, app_map, gradle, "0.2.0")[2]  # resuming does not count twice
    assert older(["v0.1.0", "v0.2.0", "v0.10.0", "notes"], "0.2.0") == ["v0.1.0"]
    assert history(read(CHANGELOG))[0]["version"] == "Unreleased"
    assert any(s["screens"] for s in guide())
    print("release self-check ok")


def main(args: list):
    global DRY
    if args == ["check"]:
        return check()
    if args == ["site"]:
        return step_site()
    if len(args) >= 2 and args[0] == "plan":
        DRY = True
        number(args[1])
        return release(args[1], "check")
    if args and "--yes" in args:
        number(args[0])
        start = args[args.index("--from") + 1] if "--from" in args else "check"
        if start not in STEPS:
            raise Stop(f"--from takes one of: {', '.join(STEPS)}")
        return release(args[0], start)
    raise Stop(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
