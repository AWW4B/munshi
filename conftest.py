import os
import io
import json
import shutil
import zipfile
from pathlib import Path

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


class FakeLLM:
    """Stands in for munshi_cloud.llm.LLMClient. Replies are scripted per structured-output schema name:

        FakeLLM(interpretation=[{...}, {...}], answer_template={"template": "..."})

    A list is consumed one reply per call; a bare dict or string is returned every time. A reply may also be an
    Exception (raised) or a callable(messages, system) returning one of those. Every call is recorded in .calls.
    """

    def __init__(self, enabled: bool = True, model: str = "fake-model", **script):
        from munshi_cloud.aiconfig import ModelConfig

        self.enabled, self.model, self.component = enabled, model, "fake"
        self.config = ModelConfig(model=model)
        self.script = {k: list(v) if isinstance(v, list) else v for k, v in script.items()}
        self.calls: list[dict] = []
        self._shared = self

    def for_component(self, component: str) -> "FakeLLM":
        view = type(self).__new__(type(self))
        view.__dict__.update(self.__dict__)
        view.component, view._shared = component, self._shared
        return view

    def count(self, schema_name: str | None = None, component: str | None = None) -> int:
        return sum(1 for c in self._shared.calls if (schema_name is None or c["schema"] == schema_name) and (component is None or c["component"] == component))

    async def complete(self, messages, *, system="", json_schema=None, schema_name="reply", max_tokens=None, temperature=None,
                       want_logprobs=False, trace=None):
        from munshi_cloud.llm import LLMNotConfigured, LLMResult, estimate_tokens

        if not self.enabled:
            raise LLMNotConfigured("fake llm disabled")
        shared = self._shared
        shared.calls.append({"component": self.component, "schema": schema_name, "messages": messages, "system": system, "want_logprobs": want_logprobs})
        script = shared.script.get(schema_name)
        reply = script.pop(0) if isinstance(script, list) and script else script
        if reply is None or reply == []:
            raise AssertionError(f"FakeLLM has no scripted reply for schema {schema_name!r}")
        if callable(reply):
            reply = reply(messages, system)
        if isinstance(reply, Exception):
            raise reply
        text = reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)
        result = LLMResult(text=text, provider="fake", model=self.model, component=self.component,
                           input_tokens=estimate_tokens(system) + sum(estimate_tokens(str(m["content"])) for m in messages),
                           output_tokens=estimate_tokens(text), ttft_ms=5, total_ms=10)
        if trace is not None:       # the same observability the real client provides
            trace.prompts.append({"component": self.component, "provider": "fake", "model": self.model, "system": system, "messages": messages, "schema": schema_name if json_schema else None,
                                  "params": {"temperature": 0.2, "max_tokens": max_tokens or 800, "reasoning_effort": ""}, "response": None})
            trace.add_result(result)
        return result


def interp(**over) -> dict:
    """A complete interpreter reply (the structured-output object), overridable field by field."""
    base = {
        "language": "ur", "language_confidence": 0.95, "intent": "query", "interpretation": "Aap aaj ki sale poochh rahe hain",
        "interpretation_english": "You are asking about today's sales", "interpretation_confidence": 0.95, "translation_confidence": 0.95,
        "action": "catalogue", "catalogue_id": "sales_today", "amount": 0, "spec_json": "", "reply": "",
        "entry": {"kind": "none", "party": "", "amount": 0, "on_credit": False, "note": "", "items": []},
    }
    base.update(over)
    return base


@pytest.fixture(scope="session")
def _kms_directory(tmp_path_factory):
    return tmp_path_factory.mktemp("kms")


@pytest.fixture(autouse=True)
def _local_key_service(monkeypatch, _kms_directory):
    """Tests use the development key service, with its key files in a throwaway directory instead of the working directory."""
    monkeypatch.setenv("MUNSHI_KMS_LOCAL_DIR", str(_kms_directory))


@pytest.fixture(autouse=True)
def _postgres_schema_per_test(monkeypatch):
    """Run the whole suite on PostgreSQL by setting MUNSHI_TEST_DATABASE_URL (product plan M1.1). Every test gets its own schema in
    that database, dropped afterwards, so tests stay independent exactly as they are with one SQLite file per test. Without the
    variable this does nothing and the suite runs on SQLite as before."""
    url = os.environ.get("MUNSHI_TEST_DATABASE_URL", "").strip()
    if not url:
        yield
        return
    import uuid

    import psycopg

    prefix = f"t{uuid.uuid4().hex[:10]}"
    monkeypatch.setenv("MUNSHI_DATABASE_URL", url)
    monkeypatch.setenv("MUNSHI_DATABASE_SCHEMA_PREFIX", prefix)      # one schema per database path, see db.open_database
    yield
    with psycopg.connect(url, autocommit=True) as conn:
        for (name,) in conn.execute("SELECT schema_name FROM information_schema.schemata WHERE schema_name LIKE %s", (prefix + r"\_%",)).fetchall():
            conn.execute(f'DROP SCHEMA IF EXISTS "{name}" CASCADE')
