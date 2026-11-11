import hashlib

import pytest
from conftest import make_package as package
from munshi_agent import updater


GOOD = package({"munshi_agent/__init__.py": '__version__ = "1.1.0"\n', "munshi_protocol/__init__.py": ""})


def install(home, data=GOOD, version="1.1.0", current="1.0.0", sha=None):
    return updater.install_package(home, version, data, sha or hashlib.sha256(data).hexdigest(), current)


def test_install_then_confirm(tmp_path):
    target = install(tmp_path)
    assert (target / "munshi_agent" / "__init__.py").exists()
    assert updater.select_code_path(tmp_path) == target
    updater.confirm_running_version(tmp_path)
    for _ in range(5):
        assert updater.select_code_path(tmp_path) == target


def test_unconfirmed_update_rolls_back(tmp_path):
    install(tmp_path)
    updater.confirm_running_version(tmp_path)
    second = package({"munshi_agent/__init__.py": '__version__ = "1.2.0"\n'})
    install(tmp_path, second, "1.2.0", "1.1.0")
    assert updater.select_code_path(tmp_path).name == "1.2.0"
    assert updater.select_code_path(tmp_path).name == "1.2.0"
    assert updater.select_code_path(tmp_path).name == "1.1.0"  # third start without confirmation


@pytest.mark.parametrize(
    "kwargs",
    [
        {"sha": "0" * 64},
        {"version": "1.0.0"},
        {"version": "0.9.0"},
        {"data": package({"../evil.py": "x", "munshi_agent/__init__.py": ""})},
        {"data": package({"other/__init__.py": ""})},
    ],
)
def test_bad_updates_are_refused(tmp_path, kwargs):
    with pytest.raises(updater.UpdateError):
        install(tmp_path, **kwargs)
    assert updater.select_code_path(tmp_path) is None
