import io
import json
import shutil
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

POS_DB = Path(__file__).parent / "pos" / "database" / "database.sqlite"


@pytest.fixture
def shop_db(tmp_path) -> Path:
    """A private copy of the local NexoPOS database (installed + demo data + credit sales)."""
    if not POS_DB.exists() or POS_DB.stat().st_size == 0:
        pytest.skip("NexoPOS database not installed; see MUNSHI_IMPLEMENTATION_STATUS.md for setup")
    target = tmp_path / "shop.sqlite"
    shutil.copy(POS_DB, target)
    return target


def make_package(files: dict[str, str]) -> bytes:
    """An in-memory zip, shaped like an agent update package."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


class FakeAnthropic:
    """Stands in for anthropic.AsyncAnthropic; records each request and returns a canned plan."""

    def __init__(self, plan: dict, stop_reason: str = "end_turn"):
        self.requests = []
        self._plan, self._stop = plan, stop_reason
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs):
        self.requests.append(kwargs)
        return SimpleNamespace(stop_reason=self._stop, content=[SimpleNamespace(type="text", text=json.dumps(self._plan))])
