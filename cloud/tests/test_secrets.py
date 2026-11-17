import json
import logging

import pytest
from munshi_cloud.secrets import SecretsError, environment, load_secrets, refuse_dotenv_outside_development


class FakeSecretsManager:
    def __init__(self, payload=None, fail=None):
        self.payload, self.fail, self.calls = payload, fail, []

    def get_secret_value(self, SecretId):
        self.calls.append(SecretId)
        if self.fail:
            raise self.fail
        return {"SecretString": json.dumps(self.payload)}


def test_env_mode_loads_nothing():
    env = {}
    assert load_secrets(FakeSecretsManager({"OPENAI_API_KEY": "x"}), env) == [] and env == {}


def test_aws_mode_sets_allowed_names_and_never_overwrites():
    env = {"MUNSHI_SECRETS": "aws", "MUNSHI_SECRETS_ID": "munshi/prod", "OPENAI_API_KEY": "from-operator"}
    client = FakeSecretsManager({"OPENAI_API_KEY": "from-store", "XAI_API_KEY": "xai-1", "WHATSAPP_APP_SECRET": "ws-1", "MUNSHI_DATABASE_URL": "postgresql://u:p@h/db"})
    applied = load_secrets(client, env)
    assert sorted(applied) == ["MUNSHI_DATABASE_URL", "WHATSAPP_APP_SECRET", "XAI_API_KEY"]
    assert env["OPENAI_API_KEY"] == "from-operator" and env["XAI_API_KEY"] == "xai-1" and client.calls == ["munshi/prod"]


def test_names_outside_the_allow_list_are_ignored(caplog):
    env = {"MUNSHI_SECRETS": "aws", "MUNSHI_SECRETS_ID": "s"}
    client = FakeSecretsManager({"MUNSHI_PLUGINS": "evil.module", "MUNSHI_DEV_ALLOWED_IPS": "0.0.0.0/0", "PATH": "/tmp", "OPENAI_API_KEY": "k"})
    with caplog.at_level(logging.INFO, logger="munshi.secrets"):
        applied = load_secrets(client, env)
    assert applied == ["OPENAI_API_KEY"]
    assert "MUNSHI_PLUGINS" not in env and "PATH" not in env and "MUNSHI_DEV_ALLOWED_IPS" not in env
    assert "evil.module" not in caplog.text   # values are never logged


def test_errors_never_contain_secret_values_or_provider_messages():
    env = {"MUNSHI_SECRETS": "aws", "MUNSHI_SECRETS_ID": "s"}
    with pytest.raises(SecretsError) as caught:
        load_secrets(FakeSecretsManager(fail=RuntimeError("AccessDenied token=AKIA-SECRET-VALUE")), env)
    assert "AKIA" not in str(caught.value)
    with pytest.raises(SecretsError, match="JSON object"):
        load_secrets(FakeSecretsManager(["not", "a", "dict"]), env)
    with pytest.raises(SecretsError, match="MUNSHI_SECRETS_ID"):
        load_secrets(FakeSecretsManager({}), {"MUNSHI_SECRETS": "aws"})
    with pytest.raises(SecretsError, match="'env' or 'aws'"):
        load_secrets(FakeSecretsManager({}), {"MUNSHI_SECRETS": "vault"})


def test_non_string_values_are_skipped():
    env = {"MUNSHI_SECRETS": "aws", "MUNSHI_SECRETS_ID": "s"}
    assert load_secrets(FakeSecretsManager({"OPENAI_API_KEY": 123, "XAI_API_KEY": "ok"}), env) == ["XAI_API_KEY"]


def test_environment_names(monkeypatch):
    monkeypatch.delenv("MUNSHI_ENV", raising=False)
    assert environment() == "development"
    monkeypatch.setenv("MUNSHI_ENV", "Production")
    assert environment() == "production"
    monkeypatch.setenv("MUNSHI_ENV", "prod")
    with pytest.raises(SecretsError):
        environment()


def test_dotenv_is_refused_outside_development(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("OPENAI_API_KEY=sk-test", encoding="utf-8")
    monkeypatch.setenv("MUNSHI_ENV", "development")
    refuse_dotenv_outside_development(tmp_path)          # fine for a developer
    for name in ("staging", "production"):
        monkeypatch.setenv("MUNSHI_ENV", name)
        with pytest.raises(SecretsError, match=r"\.env"):
            refuse_dotenv_outside_development(tmp_path)
    monkeypatch.setenv("MUNSHI_ENV", "production")
    refuse_dotenv_outside_development(tmp_path / "elsewhere")   # no file, no problem
