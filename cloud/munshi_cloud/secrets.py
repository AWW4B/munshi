"""Where secrets come from (product plan M1.5, docs/product-plan/03 section 3.7 and 06 section 6).

  MUNSHI_ENV      development (default) | staging | production
  MUNSHI_SECRETS  env (default): secrets are already in the process environment (a developer's shell, or the container's task definition)
                  aws: read one AWS Secrets Manager secret (MUNSHI_SECRETS_ID, a JSON object of NAME -> value) at start-up

Rules, all enforced here and tested:
  * A variable that is already set in the environment is never overwritten, so an operator can always override a stored value.
  * Only names on an allow-list are accepted from the secret store (provider keys, WhatsApp, database URL), so a mistaken or
    hostile entry cannot change unrelated behaviour such as MUNSHI_PLUGINS or MUNSHI_DEV_ALLOWED_IPS.
  * Values are never logged, returned in an error message, or kept anywhere except the process environment.
  * Outside development, a `.env` file in the working directory stops start-up: secrets in a file next to the code are exactly
    what this design removes. (The development-only .env loader itself lives on the POS-discovery branch and is gated there.)
"""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path

log = logging.getLogger("munshi.secrets")

ENVIRONMENTS = ("development", "staging", "production")
ALLOWED = re.compile(
    r"^(OPENAI_API_KEY|ANTHROPIC_API_KEY|XAI_API_KEY|GROQ_API_KEY|AZURE_SPEECH_KEY|AZURE_SPEECH_REGION|"
    r"WHATSAPP_[A-Z_]+|TWILIO_[A-Z_]+|MUNSHI_DATABASE_URL|MUNSHI_REDIS_URL|MUNSHI_[A-Z_]*(API_KEY|SECRET|PASSWORD|TOKEN))$"
)


class SecretsError(RuntimeError):
    """Raised for configuration mistakes. The message never contains a secret value."""


def environment() -> str:
    value = os.environ.get("MUNSHI_ENV", "development").strip().lower()
    if value not in ENVIRONMENTS:
        raise SecretsError(f"MUNSHI_ENV must be one of {', '.join(ENVIRONMENTS)} (got {value!r}).")
    return value


def refuse_dotenv_outside_development(cwd: str | os.PathLike | None = None) -> None:
    if environment() != "development" and (Path(cwd or Path.cwd()) / ".env").exists():
        raise SecretsError(
            "A .env file was found next to the application while MUNSHI_ENV is not 'development'. "
            "Secrets must come from the secret store or the container environment. Remove the file."
        )


def _aws_client():
    try:
        import boto3  # imported lazily: only the AWS backend needs it
    except ImportError as exc:  # pragma: no cover - depends on the deployment image
        raise SecretsError("MUNSHI_SECRETS=aws needs the boto3 package installed.") from exc
    return boto3.client("secretsmanager", region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"))


def load_secrets(client=None, env=None) -> list[str]:
    """Copy allowed secrets into the environment. Returns the NAMES that were set (never the values)."""
    env = os.environ if env is None else env
    mode = env.get("MUNSHI_SECRETS", "env").strip().lower()
    if mode == "env":
        return []
    if mode != "aws":
        raise SecretsError("MUNSHI_SECRETS must be 'env' or 'aws'.")
    secret_id = env.get("MUNSHI_SECRETS_ID", "").strip()
    if not secret_id:
        raise SecretsError("MUNSHI_SECRETS=aws needs MUNSHI_SECRETS_ID (the Secrets Manager secret name or ARN).")
    try:
        raw = (client or _aws_client()).get_secret_value(SecretId=secret_id)["SecretString"]
        values = json.loads(raw)
    except SecretsError:
        raise
    except Exception as exc:  # noqa: BLE001 - never include the provider's message: it can echo request details
        raise SecretsError(f"Could not read the secret {secret_id!r} ({type(exc).__name__}).") from None
    if not isinstance(values, dict):
        raise SecretsError("The secret must be a JSON object of NAME -> value.")
    applied, skipped = [], []
    for name, value in values.items():
        if not isinstance(name, str) or not isinstance(value, str) or not ALLOWED.match(name):
            skipped.append(str(name)[:60])
        elif name not in env:
            env[name] = value
            applied.append(name)
    if skipped:
        log.warning("secret store entries ignored because their names are not allowed: %s", ", ".join(sorted(skipped)))
    log.info("loaded %d secret(s) from the secret store", len(applied))
    return applied


def load_dotenv_for_development(path: str | os.PathLike = ".env", env=None) -> list[str]:
    """Development convenience: read KEY=VALUE lines from a local .env into the environment. Only when MUNSHI_ENV is development
    (outside it the file is refused by refuse_dotenv_outside_development), and never over a variable that is already set.
    Returns the names loaded. Supports comments and simple quoting; no shell expansion."""
    import shlex

    env = os.environ if env is None else env
    file = Path(path)
    if not file.is_file():
        return []
    declared = {}
    for raw in file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if re.fullmatch(r"[A-Z][A-Z0-9_]*", key):
            try:
                parts = shlex.split(value, comments=True, posix=True)
            except ValueError:
                parts = [value.strip()]
            declared[key] = parts[0] if parts else ""
    mode = (env.get("MUNSHI_ENV") or declared.get("MUNSHI_ENV") or "development").strip().lower()
    if mode != "development":
        return []
    loaded = []
    for key, value in declared.items():
        if key not in env:
            env[key] = value
            loaded.append(key)
    return loaded
