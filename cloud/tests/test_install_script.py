"""deploy/install.sh, run against a stand-in for the VM: a fake venv python, a fake systemctl/sudo/curl, and a fake site-packages.

Nothing real is installed and no service is touched. What is checked is the script's own logic: the order of the steps, that a bad
checksum stops everything, that a failure at any later step puts the saved version back and exits non-zero, and that it can run twice.
"""

import hashlib
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "deploy" / "install.sh"


def _bash() -> str | None:
    for candidate in (os.environ.get("MUNSHI_TEST_BASH"), r"C:\Program Files\Git\bin\bash.exe", shutil.which("bash")):
        if candidate and Path(candidate).exists() and "system32" not in str(candidate).lower():      # not the WSL launcher
            return candidate
    return None


BASH = _bash()
pytestmark = pytest.mark.skipif(BASH is None or not hasattr(os, "getpid"), reason="needs bash")

FAKE_PYTHON = r'''#!/usr/bin/env bash
# a stand-in for /opt/munshi/venv/bin/python
LIB="$FAKE_LIB"; LOG="$FAKE_LOG"
version() { cat "$LIB/munshi_cloud/VERSION" 2>/dev/null || echo none; }
if [ "$1" = "-c" ]; then echo "$LIB"; exit 0; fi
if [ "$1" = "-m" ] && [ "$2" = "pip" ]; then
  case "$3" in
    freeze) [ "$(version)" != none ] && echo "munshi-cloud==1.0.0 (code $(version))"; exit 0 ;;
    install)
      echo "pip install $*" >> "$LOG"
      [ "$FAKE_FAIL" = "pip" ] && exit 1
      mkdir -p "$LIB/munshi_cloud" "$LIB/munshi_protocol" "$LIB/munshi_cloud-1.0.0.dist-info"
      echo "$FAKE_NEW" > "$LIB/munshi_cloud/VERSION"; echo x > "$LIB/munshi_protocol/__init__.py"; exit 0 ;;
  esac
fi
if [ "$1" = "-m" ] && [ "$2" = "munshi_cloud" ]; then
  echo "munshi_cloud $3 $4 $5 (code $(version), cwd $(pwd))" >> "$LOG"
  [ "$3" = "db-migrate" ] && [ "$5" = "logs" ] && [ "$FAKE_FAIL" = "migrate" ] && exit 1
  [ "$3" = "doctor" ] && [ "$FAKE_FAIL" = "doctor" ] && [ "$(version)" = "$FAKE_NEW" ] && exit 1
  exit 0
fi
exit 2
'''
FAKE_SUDO = '#!/usr/bin/env bash\nexec "$@"\n'
FAKE_SYSTEMCTL = '#!/usr/bin/env bash\necho "systemctl $* (code $(cat "$FAKE_LIB/munshi_cloud/VERSION" 2>/dev/null))" >> "$FAKE_LOG"\n'
FAKE_CURL = '''#!/usr/bin/env bash
[ "$FAKE_FAIL" = "health" ] && [ "$(cat "$FAKE_LIB/munshi_cloud/VERSION" 2>/dev/null)" = "$FAKE_NEW" ] && exit 22
echo '{"status": "ok"}'
'''


def _msys(path: Path) -> str:
    """A path as bash wants it in PATH: C:/x/y becomes /c/x/y under Git Bash on Windows; unchanged elsewhere."""
    text = path.as_posix()
    return "/" + text[0].lower() + text[2:] if os.name == "nt" and text[1:3] == ":/" else text


def _write(path: Path, text: str, executable: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())
    if executable:
        path.chmod(path.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def vm(tmp_path):
    home, lib, bundle, stubs = tmp_path / "opt-munshi", tmp_path / "site-packages", tmp_path / "bundle", tmp_path / "stubs"
    _write(home / "venv" / "bin" / "python", FAKE_PYTHON)
    for name, text in (("sudo", FAKE_SUDO), ("systemctl", FAKE_SYSTEMCTL), ("curl", FAKE_CURL)):
        _write(stubs / name, text)
    (lib / "munshi_cloud").mkdir(parents=True)                                  # what is installed now: "OLD"
    (lib / "munshi_cloud" / "VERSION").write_bytes(b"OLD\n")
    (lib / "munshi_cloud-1.0.0.dist-info").mkdir()
    (lib / "munshi_protocol").mkdir()
    (lib / "munshi_protocol" / "__init__.py").write_bytes(b"old\n")
    (bundle / "wheels").mkdir(parents=True)
    for name in ("munshi_cloud-1.0.0-py3-none-any.whl", "munshi_protocol-1.0.0-py3-none-any.whl"):
        (bundle / "wheels" / name).write_bytes(b"wheel " + name.encode())
    (bundle / "SHA256SUMS").write_bytes("".join(f"{hashlib.sha256(w.read_bytes()).hexdigest()}  wheels/{w.name}\n" for w in sorted((bundle / "wheels").iterdir())).encode())
    shutil.copyfile(SCRIPT, bundle / "install.sh")
    (tmp_path / "munshi.env").write_bytes(b"SOME_SETTING=1\n")
    (home / "rollback").mkdir(parents=True, exist_ok=True)

    class VM:
        pass

    v = VM()
    v.home, v.lib, v.bundle, v.log = home, lib, bundle, tmp_path / "calls.log"
    v.log.write_bytes(b"")

    def run(fail="", new="NEW"):
        env = {**os.environ, "MUNSHI_HOME": home.as_posix(), "MUNSHI_ENV_FILE": (tmp_path / "munshi.env").as_posix(),
               "FAKE_LIB": lib.as_posix(), "FAKE_LOG": v.log.as_posix(), "FAKE_FAIL": fail, "FAKE_NEW": new,
               "MUNSHI_HEALTH_TIMEOUT": "3", "MUNSHI_POLL_INTERVAL": "1"}
        # The stubs go first on PATH inside bash itself: Git Bash puts its own folders in front of whatever PATH it is started with.
        launcher = f'export PATH="{_msys(stubs)}:$PATH"; exec bash "$0"'
        return subprocess.run([BASH, "-c", launcher, (bundle / "install.sh").as_posix()], env=env, capture_output=True, text=True, timeout=120)

    v.run = run
    v.installed = lambda: (lib / "munshi_cloud" / "VERSION").read_bytes().decode().strip() if (lib / "munshi_cloud" / "VERSION").exists() else None
    v.calls = lambda: v.log.read_bytes().decode()
    return v


def test_success_runs_every_step_in_order_and_installs_the_new_version(vm):
    result = vm.run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert vm.installed() == "NEW"
    assert "--force-reinstall --no-deps" in vm.calls()
    order = [vm.calls().index(s) for s in ("pip install", "db-migrate --target logs", "db-migrate --target core", "systemctl restart munshi", "doctor")]
    assert order == sorted(order)
    saved = list((vm.home / "rollback").iterdir())
    assert len(saved) == 1 and (saved[0] / "site" / "munshi_cloud" / "VERSION").read_bytes().decode().strip() == "OLD"
    assert "munshi-cloud==1.0.0" in (saved[0] / "freeze.txt").read_bytes().decode()


def test_the_migrations_and_doctor_run_from_the_install_root_with_the_settings_file(vm):
    assert vm.run().returncode == 0
    migrate_lines = [line for line in vm.calls().splitlines() if line.startswith("munshi_cloud ")]
    assert len(migrate_lines) == 3 and all(vm.home.name in line for line in migrate_lines)


def test_a_bad_checksum_changes_nothing(vm):
    (vm.bundle / "wheels" / "munshi_cloud-1.0.0-py3-none-any.whl").write_bytes(b"tampered")
    result = vm.run()
    assert result.returncode != 0 and "SHA256SUMS" in (result.stdout + result.stderr)
    assert vm.installed() == "OLD" and vm.calls() == "" and not list((vm.home / "rollback").iterdir())


@pytest.mark.parametrize("fail", ["pip", "migrate", "health", "doctor"])
def test_a_failure_puts_the_saved_version_back_and_exits_non_zero(vm, fail):
    result = vm.run(fail=fail)
    assert result.returncode != 0, result.stdout + result.stderr
    assert vm.installed() == "OLD"                                     # the saved copy is back
    assert (vm.lib / "munshi_protocol" / "__init__.py").read_bytes().decode().strip() == "old"
    assert "previous version has been put back" in result.stderr
    if fail != "pip":
        assert vm.calls().strip().splitlines()[-1].startswith("systemctl restart munshi (code OLD)")       # restarted on the old code


def test_it_can_be_run_again(vm):
    assert vm.run().returncode == 0
    assert vm.run().returncode == 0
    assert vm.installed() == "NEW"
    assert len(list((vm.home / "rollback").iterdir())) >= 1


def test_the_first_install_has_nothing_to_roll_back_to(vm):
    shutil.rmtree(vm.lib / "munshi_cloud")
    shutil.rmtree(vm.lib / "munshi_protocol")
    shutil.rmtree(vm.lib / "munshi_cloud-1.0.0.dist-info")
    result = vm.run(fail="doctor")
    assert result.returncode != 0 and "first install" in (result.stdout + result.stderr)


def test_the_script_never_mentions_a_secret_value():
    text = SCRIPT.read_text()
    assert "OPENAI_API_KEY" not in text and "password" not in text.lower() and "cat \"$ENV_FILE\"" not in text
