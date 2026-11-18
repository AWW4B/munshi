"""The shared cloud server is installed WITHOUT the shop-side agent package.

On the VM: `pip install ./protocol "./cloud[oracle]"`. The agent (munshi_agent: the shop's encrypted database and the POS
agent) belongs on the shop computer. A cloud that imports it at start-up would crash on the VM while every test, which
installs everything, stayed green -- so this runs the cloud in a process where munshi_agent cannot be imported at all.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run_without_agent(code: str) -> subprocess.CompletedProcess:
    """Run `code` in a fresh interpreter that has the cloud and protocol on its path and cannot import munshi_agent."""
    prelude = textwrap.dedent(f"""
        import sys
        sys.path[:0] = [{str(ROOT / "cloud")!r}, {str(ROOT / "protocol")!r}]
        class _Block:
            def find_spec(self, name, path=None, target=None):
                if name == "munshi_agent" or name.startswith("munshi_agent."):
                    raise ImportError("No module named munshi_agent: it is not installed on the cloud server")
        sys.meta_path.insert(0, _Block())
    """)
    return subprocess.run([sys.executable, "-c", prelude + textwrap.dedent(code)], capture_output=True, text=True, cwd=ROOT, timeout=180)


def test_the_cloud_application_builds_without_the_agent_package(tmp_path):
    result = run_without_agent(f"""
        from munshi_cloud.app import Settings, create_app
        app = create_app(Settings(db_path={str(tmp_path / 'c.sqlite')!r}, role="cloud"))
        print(len(list(app.router.routes())))
    """)
    assert result.returncode == 0, result.stderr[-1500:]
    assert int(result.stdout.strip().splitlines()[-1]) > 50


def test_the_generator_and_doctor_paths_import_without_the_agent_package():
    result = run_without_agent("""
        import munshi_cloud.setup, munshi_cloud.production, munshi_cloud.agentproxy, munshi_cloud.posport
        print("ok")
    """)
    assert result.returncode == 0 and "ok" in result.stdout, result.stderr[-1500:]


def test_the_shop_side_pieces_do_need_it():
    """The other direction, so the first test cannot pass for the wrong reason: the hub's POS set-up imports the agent."""
    result = run_without_agent("import munshi_cloud.hub.pos")
    assert result.returncode != 0 and "munshi_agent" in result.stderr
