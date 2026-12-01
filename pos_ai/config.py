"""Environment configuration and request-scoped credential/path helpers."""
from __future__ import annotations

import ipaddress
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env_file(path: Path) -> None:
    """Minimal .env loader which never overrides existing environment values."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip("'\"")
        if key and key not in os.environ:
            os.environ[key] = value


_load_env_file(BASE_DIR / ".env")


def resolve_db_path(explicit: str | os.PathLike | None = None) -> str:
    """Resolve a request's DB without mutating process-global configuration.

    ``POS_DATA_DIR`` is supported directly so custom UniversaPOS data locations
    work even when POS_AI_DB is absent.  Integrations should pass app.db.DB_PATH
    explicitly, which also handles paths changed after this module was imported.
    """
    if explicit:
        return str(Path(explicit).expanduser().resolve())
    env_path = os.getenv("POS_AI_DB")
    if env_path:
        return str(Path(env_path).expanduser().resolve())
    data_dir = os.getenv("POS_DATA_DIR")
    if data_dir:
        return str((Path(data_dir).expanduser() / "universapos.db").resolve())
    return str((BASE_DIR.parent / "universapos" / "data" / "universapos.db").resolve())


# Kept for backwards compatibility; new request code uses resolve_db_path().
DB_PATH = resolve_db_path()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL") or None

ROW_LIMIT = int(os.getenv("POS_AI_ROW_LIMIT", "200"))
QUERY_TIMEOUT_S = float(os.getenv("POS_AI_TIMEOUT", "10"))
DB_CONNECT_TIMEOUT_S = float(os.getenv("POS_AI_DB_TIMEOUT", "5"))
HOST = os.getenv("POS_AI_HOST", "127.0.0.1")
PORT = int(os.getenv("POS_AI_PORT", "8610"))
API_KEY = os.getenv("POS_AI_API_KEY", "")
GLOSSARY_PATH = BASE_DIR / "urdu_glossary.json"

STT_MODEL = os.getenv("POS_AI_STT_MODEL", "gpt-transcribe")
TTS_MODEL = os.getenv("POS_AI_TTS_MODEL", "gpt-realtime-2.1-mini")
TTS_VOICE = os.getenv("POS_AI_TTS_VOICE", "marin")
LLM_TIMEOUT_S = float(os.getenv("POS_AI_LLM_TIMEOUT", "20"))
MAX_AUDIO_BYTES = int(os.getenv("POS_AI_MAX_AUDIO_MB", "25")) * 1024 * 1024
MAX_QUESTION_CHARS = int(os.getenv("POS_AI_MAX_QUESTION_CHARS", "4000"))

ANALYTICS_PATH = Path(os.getenv("POS_AI_ANALYTICS", str(BASE_DIR / "data" / "analytics.jsonl")))
CACHE_TTL = int(os.getenv("POS_AI_CACHE_TTL", "300"))
CACHE_MAX_ENTRIES = int(os.getenv("POS_AI_CACHE_MAX_ENTRIES", "256"))
DOCS_CACHE_MAX_ENTRIES = int(os.getenv("POS_AI_DOCS_CACHE_MAX_ENTRIES", "8"))

# Deny by default, independently of role allowlists or generated SQL.
HIDDEN_TABLES = {
    "schema_migrations", "sessions", "sqlite_sequence", "sqlite_stat1",
    "backups", "counters", "ext_connections", "ext_tables", "recycle_bin",
    "settings", "users", "roles", "audit_log", "secrets", "credentials", "agent_memory",
}
HIDDEN_COLUMNS = {
    "password", "password_hash", "token", "hash", "secret", "secret_key",
    "api_key", "openai_api_key", "access_token", "refresh_token", "key",
    "value",  # settings.value is defense-in-depth if a schema aliases settings.
}


def is_loopback_host(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def validate_server_security(host: str | None = None, api_key: str | None = None) -> None:
    """Never expose the unauthenticated standalone selector beyond loopback."""
    selected_host = HOST if host is None else host
    selected_key = API_KEY if api_key is None else api_key
    if not is_loopback_host(selected_host) and not selected_key:
        raise RuntimeError(
            "Refusing non-loopback standalone startup without POS_AI_API_KEY. "
            "Set a strong API key or bind POS_AI_HOST to 127.0.0.1."
        )
