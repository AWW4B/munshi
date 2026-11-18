import os

import pytest

pytest.importorskip("cryptography")

from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from munshi_cloud.kms import AwsKms, KmsError, LocalKms, build_kms, decrypt_field, encrypt_field  # noqa: E402
from munshi_cloud.secrets import SecretsError  # noqa: E402


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("MUNSHI_ENV", "development")
    return LocalKms(tmp_path / "kms")


def test_field_encryption_round_trip_and_binding(local):
    key = local.generate_data_key("munshi/ai-content")
    blob = encrypt_field(key.plaintext, "Ali ka hisab 0300-1234567".encode(), b"req_1|query")
    assert b"Ali" not in blob
    assert decrypt_field(key.plaintext, blob, b"req_1|query") == "Ali ka hisab 0300-1234567".encode()
    with pytest.raises(KmsError):                            # copied to another request or column: refuses
        decrypt_field(key.plaintext, blob, b"req_2|query")
    with pytest.raises(KmsError):
        decrypt_field(key.plaintext, blob, b"req_1|output")
    tampered = bytearray(blob)
    tampered[-1] ^= 1
    with pytest.raises(KmsError):
        decrypt_field(key.plaintext, bytes(tampered), b"req_1|query")
    assert encrypt_field(key.plaintext, b"same", b"a") != encrypt_field(key.plaintext, b"same", b"a")   # fresh nonce every time


def test_data_key_wrapping_survives_a_restart_and_is_bound_to_the_key_id(local, tmp_path, monkeypatch):
    key = local.generate_data_key("munshi/ai-content")
    again = LocalKms(tmp_path / "kms")                       # a new process reading the same key files
    assert again.decrypt_data_key(key.wrapped, "munshi/ai-content") == key.plaintext
    with pytest.raises(KmsError):
        again.decrypt_data_key(key.wrapped, "munshi/other")
    assert LocalKms(tmp_path / "elsewhere").generate_data_key("munshi/ai-content").wrapped != key.wrapped
    other = LocalKms(tmp_path / "elsewhere")
    with pytest.raises(KmsError):
        other.decrypt_data_key(key.wrapped, "munshi/ai-content")   # a different master key cannot unwrap it


def test_signature_verifies_with_the_published_public_key(local):
    signature = local.sign("munshi/jwt", b"header.payload")
    public = serialization.load_der_public_key(local.public_key_der("munshi/jwt"))
    public.verify(signature, b"header.payload", ec.ECDSA(hashes.SHA256()))
    with pytest.raises(Exception):
        public.verify(signature, b"header.payloaD", ec.ECDSA(hashes.SHA256()))


def test_local_kms_refuses_outside_development(tmp_path, monkeypatch):
    """Unchanged behaviour: without MUNSHI_KMS_ALLOW_LOCAL the local key service will not run in production."""
    for name in ("staging", "production"):
        monkeypatch.setenv("MUNSHI_ENV", name)
        monkeypatch.delenv("MUNSHI_KMS_ALLOW_LOCAL", raising=False)
        with pytest.raises(SecretsError, match="not the default outside development"):
            LocalKms(tmp_path / "kms")
        monkeypatch.delenv("MUNSHI_KMS", raising=False)


def test_the_refusal_names_all_three_ways_out(tmp_path, monkeypatch):
    monkeypatch.setenv("MUNSHI_ENV", "production")
    monkeypatch.delenv("MUNSHI_KMS_ALLOW_LOCAL", raising=False)
    with pytest.raises(SecretsError) as raised:
        LocalKms(tmp_path / "kms")
    message = str(raised.value)
    for way_out in ("MUNSHI_KMS=aws", "MUNSHI_KMS_ALLOW_LOCAL=1", "MUNSHI_PRIVACY_LOG_CONTENT=none"):
        assert way_out in message


def test_local_kms_runs_in_production_when_the_operator_says_so(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("MUNSHI_ENV", "production")
    with caplog.at_level("WARNING", logger="munshi.kms"):
        kms = LocalKms(tmp_path / "kms", env={"MUNSHI_KMS_ALLOW_LOCAL": "1"})
    assert kms.name == "local"
    # The warning has to say what the operator has taken on, or the flag is a silent downgrade.
    warning = " ".join(record.getMessage() for record in caplog.records)
    assert "unreadable" in warning and "Back that folder up" in warning


def test_the_key_folder_is_not_readable_by_anyone_else(tmp_path, monkeypatch):
    monkeypatch.setenv("MUNSHI_ENV", "production")
    directory = tmp_path / "kms"
    LocalKms(directory, env={"MUNSHI_KMS_ALLOW_LOCAL": "1"})
    assert (directory / "master.key").exists()
    if os.name == "posix":
        assert directory.stat().st_mode & 0o077 == 0, "the key folder must be owner-only"
        assert (directory / "master.key").stat().st_mode & 0o077 == 0, "the key file must be owner-only"


def test_a_key_written_under_the_flag_still_decrypts_what_it_encrypted(tmp_path, monkeypatch):
    monkeypatch.setenv("MUNSHI_ENV", "production")
    first = LocalKms(tmp_path / "kms", env={"MUNSHI_KMS_ALLOW_LOCAL": "1"})
    key = first.generate_data_key("munshi/content/2026-11")
    again = LocalKms(tmp_path / "kms", env={"MUNSHI_KMS_ALLOW_LOCAL": "1"})
    assert again.decrypt_data_key(key.wrapped, "munshi/content/2026-11") == key.plaintext


def test_build_kms_defaults(monkeypatch, tmp_path):
    monkeypatch.setenv("MUNSHI_ENV", "development")
    monkeypatch.setenv("MUNSHI_KMS_LOCAL_DIR", str(tmp_path / "k"))
    assert build_kms({}).name == "local"
    with pytest.raises(KmsError):
        build_kms({"MUNSHI_KMS": "vault"})


class FakeKmsClient:
    """Mirrors the boto3 KMS call shapes (GenerateDataKey, Decrypt, Sign, GetPublicKey)."""

    def __init__(self):
        self.calls, self.fail = [], False

    def generate_data_key(self, **kw):
        self.calls.append(("generate_data_key", kw))
        return {"Plaintext": b"p" * 32, "CiphertextBlob": b"wrapped", "KeyId": kw["KeyId"]}

    def decrypt(self, **kw):
        self.calls.append(("decrypt", kw))
        if self.fail:
            raise RuntimeError("AccessDeniedException: arn:aws:kms:secret-detail")
        return {"Plaintext": b"p" * 32}

    def sign(self, **kw):
        self.calls.append(("sign", kw))
        return {"Signature": b"sig"}

    def get_public_key(self, **kw):
        self.calls.append(("get_public_key", kw))
        return {"PublicKey": b"der"}


def test_aws_backend_uses_the_documented_call_shapes():
    client = FakeKmsClient()
    kms = AwsKms(client)
    key = kms.generate_data_key("alias/munshi-ai-content")
    assert key.plaintext == b"p" * 32 and key.wrapped == b"wrapped"
    assert kms.decrypt_data_key(b"wrapped", "alias/munshi-ai-content") == b"p" * 32
    assert kms.sign("alias/munshi-jwt", b"msg") == b"sig" and kms.public_key_der("alias/munshi-jwt") == b"der"
    assert client.calls[0][1] == {"KeyId": "alias/munshi-ai-content", "KeySpec": "AES_256"}
    assert client.calls[1][1] == {"CiphertextBlob": b"wrapped", "KeyId": "alias/munshi-ai-content"}
    assert client.calls[2][1] == {"KeyId": "alias/munshi-jwt", "Message": b"msg", "MessageType": "RAW", "SigningAlgorithm": "ECDSA_SHA_256"}


def test_aws_errors_do_not_leak_provider_details():
    client = FakeKmsClient()
    client.fail = True
    with pytest.raises(KmsError) as caught:
        AwsKms(client).decrypt_data_key(b"w", "k")
    assert "secret-detail" not in str(caught.value) and "arn:" not in str(caught.value)
