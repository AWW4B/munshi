"""Build munshi-deploy-<commit>.zip: the two wheels, their checksums, and deploy/install.sh. Nothing else.

    python scripts/build_deploy_bundle.py                 # writes dist/munshi-deploy-<commit>.zip
    python scripts/build_deploy_bundle.py --out some/dir  # somewhere else
    python scripts/build_deploy_bundle.py --no-build-isolation   # use the setuptools already installed (offline)

What goes in (and only this):
    munshi-deploy-<commit>/install.sh
    munshi-deploy-<commit>/SHA256SUMS            the SHA-256 of every wheel, checked by install.sh before anything changes
    munshi-deploy-<commit>/MANIFEST.txt          the commit and the time it was built
    munshi-deploy-<commit>/wheels/munshi_protocol-*.whl
    munshi-deploy-<commit>/wheels/munshi_cloud-*.whl

The wheels are built from the committed tree, not the working folder, so what ships is what is in git. The build refuses a tree
with uncommitted changes to tracked files (pass --allow-dirty to override; the zip name then ends in -dirty). It also refuses to
write the zip if anything in it looks like a secret: a .env file, a key, a wallet, a path under /etc/munshi. The wheels carry the
package's own data (the SQL migrations, the static site) because pyproject.toml lists it; they carry no dependencies, which are
already in the VM's venv (install.sh uses --no-deps).
"""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ("protocol", "cloud")                   # directories with a pyproject.toml; munshi-cloud needs munshi-protocol
FORBIDDEN_NAME = re.compile(r"(^|/)(\.env[^/]*|munshi\.env|[^/]*\.(key|pem|p12|pfx|wallet|sso)|[^/]*wallet[^/]*|id_rsa[^/]*|tnsnames\.ora|cwallet\.sso|ewallet\.p12)$", re.IGNORECASE)
SECRET_TEXT = re.compile(rb"(BEGIN [A-Z ]*PRIVATE KEY|sk-[A-Za-z0-9_-]{20,}|OPENAI_API_KEY\s*=\s*[A-Za-z0-9_-]{8,})")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_wheels(source: Path, into: Path, isolation: bool) -> list[Path]:
    for name in PACKAGES:
        cmd = [sys.executable, "-m", "pip", "wheel", "--no-deps", "--wheel-dir", str(into), str(source / name), "--quiet", "--disable-pip-version-check"]
        if not isolation:
            cmd.append("--no-build-isolation")
        result = subprocess.run(cmd, cwd=source, capture_output=True, text=True)
        if result.returncode:
            sys.exit(f"Building {name} failed:\n{result.stdout}{result.stderr}\n"
                     "If this machine is offline, try --no-build-isolation (needs setuptools and wheel installed).")
    wheels = sorted(into.glob("*.whl"))
    if len(wheels) != len(PACKAGES):
        sys.exit(f"Expected {len(PACKAGES)} wheels, built {len(wheels)}: {[w.name for w in wheels]}")
    return wheels


def refuse_secrets(zip_path: Path) -> None:
    """Fail, and delete the zip, if any file name or any text inside looks like a secret. Source code may *mention* /etc/munshi
    (a start-up message does); what is refused is a key, a token, a wallet or a settings file."""
    def check(label: str, data: bytes) -> None:
        if SECRET_TEXT.search(data):
            zip_path.unlink(missing_ok=True)
            sys.exit(f"Refusing to ship {label}: it looks like it contains a key or token.")

    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if FORBIDDEN_NAME.search(info.filename):
                zip_path.unlink(missing_ok=True)
                sys.exit(f"Refusing to ship {info.filename}: its name looks like a secret.")
            if info.filename.endswith(".whl"):
                with z.open(info) as inner, tempfile.TemporaryFile() as tmp:
                    shutil.copyfileobj(inner, tmp)
                    tmp.seek(0)
                    with zipfile.ZipFile(tmp) as wheel:
                        for member in wheel.infolist():
                            if FORBIDDEN_NAME.search(member.filename):
                                zip_path.unlink(missing_ok=True)
                                sys.exit(f"Refusing to ship {info.filename}: it contains {member.filename}.")
                            check(f"{info.filename}:{member.filename}", wheel.read(member))
            else:
                check(info.filename, z.read(info))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", default=str(ROOT / "dist"), help="folder for the zip (default: dist/)")
    parser.add_argument("--allow-dirty", action="store_true", help="build even with uncommitted changes to tracked files")
    parser.add_argument("--no-build-isolation", action="store_true", help="build with the setuptools already installed")
    parser.add_argument("--ref", default="HEAD", help="what to build (default HEAD)")
    args = parser.parse_args(argv)

    commit = git("rev-parse", "--short=10", args.ref)
    dirty = bool(git("status", "--porcelain", "--untracked-files=no"))
    if dirty and not args.allow_dirty:
        sys.exit("The working tree has uncommitted changes to tracked files. Commit them, or pass --allow-dirty.")
    label = f"{commit}-dirty" if dirty else commit
    name = f"munshi-deploy-{label}"
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    zip_path = out / f"{name}.zip"

    with tempfile.TemporaryDirectory(prefix="munshi-bundle-") as tmp_name:
        tmp = Path(tmp_name)
        source = tmp / "src"
        source.mkdir()
        # Build from the committed tree: git archive writes exactly what is in the commit, with LF endings as committed.
        archive = tmp / "src.tar"
        subprocess.run(["git", "archive", "--format=tar", "-o", str(archive), args.ref, "protocol", "cloud", "deploy/install.sh"], cwd=ROOT, check=True)
        shutil.unpack_archive(archive, source)
        if dirty:                                   # --allow-dirty: ship the working folder as it is (new files in, deleted files out)
            for package in PACKAGES:
                shutil.rmtree(source / package)
            for rel in git("ls-files", "--cached", "--others", "--exclude-standard", *PACKAGES).splitlines():
                if (ROOT / rel).is_file():
                    (source / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(ROOT / rel, source / rel)
        wheels_dir = tmp / "wheels"
        wheels_dir.mkdir()
        wheels = build_wheels(source, wheels_dir, isolation=not args.no_build_isolation)

        install = (source / "deploy" / "install.sh").read_bytes().replace(b"\r\n", b"\n")
        sums = "".join(f"{sha256(w)}  wheels/{w.name}\n" for w in wheels).encode()
        # The migration files this build ships, so install.sh can tell which databases need `db-migrate` without asking them.
        sql_dir = source / "cloud" / "munshi_cloud" / "sql"
        sql_lines = "".join(f"sql {target}: {' '.join(sorted(f.name for f in (sql_dir / target).glob('*.sql')))}\n" for target in ("core", "logs"))
        manifest = f"commit {commit}{' (dirty)' if dirty else ''}\nbuilt {time.strftime('%Y-%m-%d %H:%M:%S %z')}\n{sql_lines}".encode()

        if zip_path.exists():
            zip_path.unlink()
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            def add(arcname: str, data: bytes, mode: int = 0o644) -> None:
                info = zipfile.ZipInfo(f"{name}/{arcname}", date_time=time.gmtime()[:6])
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = (mode | 0o100000) << 16
                z.writestr(info, data)

            add("install.sh", install, 0o755)
            add("SHA256SUMS", sums)
            add("MANIFEST.txt", manifest)
            for w in wheels:
                add(f"wheels/{w.name}", w.read_bytes())

    refuse_secrets(zip_path)
    print(f"built   {zip_path}")
    print(f"commit  {commit}{' (dirty)' if dirty else ''}")
    print(f"sha256  {sha256(zip_path)}")
    print("        compare this with `sha256sum` of the zip on the VM before you run install.sh")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
