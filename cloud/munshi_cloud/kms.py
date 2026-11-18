"""Key management (product plan M1.6, docs/product-plan/06 section 6).

Two backends behind one interface:
  aws    AWS KMS. The master key never leaves KMS. Data keys come from GenerateDataKey and are stored only in wrapped form;
         signing (JWTs, device certificates) calls KMS Sign, so the signing private key is never in this process.
  local  A master key and a signing key kept in files under a directory you choose (default .dev/kms). It exists so the whole
         system runs on a laptop. Outside development it refuses to start unless MUNSHI_KMS_ALLOW_LOCAL=1 accepts the trade:
         the key is only as safe as the disk, and losing the file makes stored prompt text permanently unreadable.

`encrypt_field` / `decrypt_field` use AES-256-GCM with the caller's associated data, so a ciphertext copied to another row or
column fails to decrypt (the observability design binds `request_id|column`).

MUNSHI_KMS = aws | local   (default: local in development, aws otherwise)
MUNSHI_KMS_LOCAL_DIR       local backend key directory
MUNSHI_KMS_ALLOW_LOCAL=1   permit the local backend outside development, with a warning (see LocalKms)
"""

from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from .secrets import SecretsError, environment

log = logging.getLogger("munshi.kms")

NONCE_BYTES = 12


class KmsError(RuntimeError):
    """Never carries key material or the provider's raw message."""


@dataclass(frozen=True)
class DataKey:
    plaintext: bytes     # 32 bytes, keep in memory only
    wrapped: bytes       # store this
    key_id: str


def _crypto():
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as exc:  # pragma: no cover - depends on the image
        raise KmsError("The cryptography package is required for key management.") from exc
    return hashes, serialization, ec, AESGCM


def encrypt_field(data_key: bytes, plaintext: bytes, aad: bytes) -> bytes:
    if len(data_key) != 32:
        raise KmsError("A data key must be 32 bytes.")
    AESGCM = _crypto()[3]
    nonce = secrets.token_bytes(NONCE_BYTES)
    return nonce + AESGCM(data_key).encrypt(nonce, plaintext, aad)


def decrypt_field(data_key: bytes, blob: bytes, aad: bytes) -> bytes:
    AESGCM = _crypto()[3]
    if len(blob) < NONCE_BYTES + 16:
        raise KmsError("Ciphertext is too short.")
    try:
        return AESGCM(data_key).decrypt(blob[:NONCE_BYTES], blob[NONCE_BYTES:], aad)
    except Exception:  # noqa: BLE001 - InvalidTag and friends: say nothing about why
        raise KmsError("Could not decrypt: wrong key or the data was altered or moved.") from None


class LocalKms:
    """Keys in a file on this machine. Development by default; production only if the operator insists.

    AWS KMS costs money and needs an account, which is a poor reason for a one-VM pilot to store no encrypted
    content at all. So production may use the local service -- but only when MUNSHI_KMS_ALLOW_LOCAL=1 says so
    deliberately, and with a warning in the log every time the server starts, because the trade is real:

      * the key sits on the same disk as the server, so anything that can read the file can read the content it
        protects. It is mode 600 and owned by the service user, and that is the whole of the protection.
      * nothing backs it up. Lose the file and every encrypted prompt and answer in the Logs database becomes
        permanently unreadable -- not deleted, unreadable. See deploy/README.md.

    Without the flag the behaviour is unchanged: start-up refuses, and the operator can either set MUNSHI_KMS=aws or
    turn content logging off and store no raw text at all."""

    name = "local"

    def __init__(self, directory: str | os.PathLike | None = None, env=None):
        env = os.environ if env is None else env
        if environment() != "development" and (env.get("MUNSHI_KMS_ALLOW_LOCAL") or "").strip() != "1":
            raise SecretsError(
                "The local key service keeps its key in a file on this machine, which is not the default outside "
                "development. Either set MUNSHI_KMS=aws, or set MUNSHI_KMS_ALLOW_LOCAL=1 to accept that the key is "
                "only as safe as the disk and that losing it makes stored prompt text unreadable, or set "
                "MUNSHI_PRIVACY_LOG_CONTENT=none so no prompt text is stored at all."
            )
        self.dir = Path(directory or env.get("MUNSHI_KMS_LOCAL_DIR") or ".dev/kms")
        self.dir.mkdir(parents=True, exist_ok=True)
        with_private_mode(self.dir)
        if environment() != "development":
            log.warning(
                "MUNSHI_KMS_ALLOW_LOCAL=1: content-encryption keys are in %s on this machine, not in a key service. "
                "Back that folder up somewhere else -- losing it makes every stored prompt and answer permanently "
                "unreadable -- and keep it out of any backup you do not control.", self.dir)
        hashes, serialization, ec, _ = _crypto()
        master = self.dir / "master.key"
        if not master.exists():
            master.write_bytes(secrets.token_bytes(32))
            with_private_mode(master)
        self._master = master.read_bytes()
        signing = self.dir / "signing.pem"
        if not signing.exists():
            key = ec.generate_private_key(ec.SECP256R1())
            signing.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
            with_private_mode(signing)
        self._signing = serialization.load_pem_private_key(signing.read_bytes(), None)

    def generate_data_key(self, key_id: str) -> DataKey:
        plaintext = secrets.token_bytes(32)
        return DataKey(plaintext, encrypt_field(self._master, plaintext, key_id.encode()), key_id)

    def decrypt_data_key(self, wrapped: bytes, key_id: str) -> bytes:
        return decrypt_field(self._master, wrapped, key_id.encode())

    def sign(self, key_id: str, message: bytes) -> bytes:
        """ECDSA P-256 / SHA-256, DER encoded (the format KMS returns)."""
        hashes, _, ec, _ = _crypto()
        return self._signing.sign(message, ec.ECDSA(hashes.SHA256()))

    def public_key_der(self, key_id: str) -> bytes:
        _, serialization, _, _ = _crypto()
        return self._signing.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)


def with_private_mode(path: Path) -> None:
    """Owner only. A directory needs the execute bit to be enterable, a file does not."""
    try:
        path.chmod(0o700 if path.is_dir() else 0o600)
    except OSError:            # on Windows the ACL is the real control and chmod means almost nothing
        pass


class AwsKms:
    """AWS KMS through boto3. `client` can be injected for tests."""

    name = "aws"

    def __init__(self, client=None):
        if client is None:
            try:
                import boto3
            except ImportError as exc:  # pragma: no cover
                raise KmsError("MUNSHI_KMS=aws needs the boto3 package installed.") from exc
            client = boto3.client("kms", region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"))
        self.client = client

    def _call(self, what: str, **kwargs):
        try:
            return getattr(self.client, what)(**kwargs)
        except Exception as exc:  # noqa: BLE001
            raise KmsError(f"KMS {what} failed ({type(exc).__name__}).") from None

    def generate_data_key(self, key_id: str) -> DataKey:
        out = self._call("generate_data_key", KeyId=key_id, KeySpec="AES_256")
        return DataKey(bytes(out["Plaintext"]), bytes(out["CiphertextBlob"]), key_id)

    def decrypt_data_key(self, wrapped: bytes, key_id: str) -> bytes:
        return bytes(self._call("decrypt", CiphertextBlob=wrapped, KeyId=key_id)["Plaintext"])

    def sign(self, key_id: str, message: bytes) -> bytes:
        return bytes(self._call("sign", KeyId=key_id, Message=message, MessageType="RAW", SigningAlgorithm="ECDSA_SHA_256")["Signature"])

    def public_key_der(self, key_id: str) -> bytes:
        return bytes(self._call("get_public_key", KeyId=key_id)["PublicKey"])


def build_kms(env=None):
    env = os.environ if env is None else env
    choice = env.get("MUNSHI_KMS", "").strip().lower() or ("local" if environment() == "development" else "aws")
    if choice == "local":
        return LocalKms()
    if choice == "aws":
        return AwsKms()
    raise KmsError("MUNSHI_KMS must be 'aws' or 'local'.")
