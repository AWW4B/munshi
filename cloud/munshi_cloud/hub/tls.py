"""Certificates for the shop server's Wi-Fi listener (docs/DESKTOP_HUB.md, "Security").

Two kinds, both made on the shop computer and never by a public authority:

* The server certificate. Phones do not trust it because a CA signed it; they trust it because its SHA-256 fingerprint came to
  them in the pairing QR code (or as a 10-character check code typed by hand). It is made once and kept, so the fingerprint
  stays the same when the computer's IP address changes. It carries no host names for the same reason: phones check the pin,
  not the name.
* A small certificate authority that signs one client certificate per approved phone, for the phone's own key (which never leaves
  the phone). The TLS listener asks every connection for a certificate from this authority; requests are then mapped to a device
  by the certificate's fingerprint and refused once that device is revoked.

Private keys live in the hub folder, readable by the account that runs Munshi only (Windows: the user's AppData; the file
permissions are left to the folder). They never leave the computer.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import os
import ssl
from dataclasses import dataclass
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

SERVER_YEARS, CLIENT_YEARS, CA_YEARS = 20, 10, 25


def fingerprint(der: bytes) -> str:
    """SHA-256 of a DER certificate, lowercase hex: what the phone pins."""
    return hashlib.sha256(der).hexdigest()


def check_code(fp_hex: str) -> str:
    """10 base32 characters (50 bits) of the fingerprint, for people who type the pairing details instead of scanning.
    Forging a certificate that matches 50 bits within the 5 minutes a pairing code lives is not practical."""
    text = base64.b32encode(bytes.fromhex(fp_hex)[:7]).decode()[:10]
    return text[:5] + "-" + text[5:]


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _write_private(path: Path, key: ec.EllipticCurvePrivateKey) -> None:
    data = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)


def _load_key(path: Path) -> ec.EllipticCurvePrivateKey:
    return serialization.load_pem_private_key(path.read_bytes(), password=None)


@dataclass
class HubTls:
    directory: Path
    hub_id: str

    @property
    def server_cert_path(self) -> Path: return self.directory / "server.crt"
    @property
    def server_key_path(self) -> Path: return self.directory / "server.key"
    @property
    def ca_cert_path(self) -> Path: return self.directory / "devices-ca.crt"
    @property
    def ca_key_path(self) -> Path: return self.directory / "devices-ca.key"

    def ensure(self) -> None:
        """Create whatever is missing. Existing files are never replaced: that would break every paired phone."""
        self.directory.mkdir(parents=True, exist_ok=True)
        if not (self.server_cert_path.exists() and self.server_key_path.exists()):
            key = ec.generate_private_key(ec.SECP256R1())
            name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Munshi shop server {self.hub_id}")])
            cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                    .serial_number(x509.random_serial_number()).not_valid_before(_now() - dt.timedelta(days=1))
                    .not_valid_after(_now() + dt.timedelta(days=365 * SERVER_YEARS))
                    .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                    .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
                    .sign(key, hashes.SHA256()))
            _write_private(self.server_key_path, key)
            self.server_cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        if not (self.ca_cert_path.exists() and self.ca_key_path.exists()):
            key = ec.generate_private_key(ec.SECP256R1())
            name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Munshi devices {self.hub_id}")])
            cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                    .serial_number(x509.random_serial_number()).not_valid_before(_now() - dt.timedelta(days=1))
                    .not_valid_after(_now() + dt.timedelta(days=365 * CA_YEARS))
                    .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                    .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False, data_encipherment=False,
                                                 key_agreement=False, key_cert_sign=True, crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
                    .sign(key, hashes.SHA256()))
            _write_private(self.ca_key_path, key)
            self.ca_cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))

    def server_fingerprint(self) -> str:
        cert = x509.load_pem_x509_certificate(self.server_cert_path.read_bytes())
        return fingerprint(cert.public_bytes(serialization.Encoding.DER))

    def server_context(self) -> ssl.SSLContext:
        """TLS 1.2+ only. A client certificate is requested but optional at the TLS layer, so a phone that is not paired yet can still
        reach the pairing endpoints; every other request is refused by the hub's guard unless the certificate maps to an active device."""
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(self.server_cert_path, self.server_key_path)
        ctx.load_verify_locations(cafile=str(self.ca_cert_path))
        ctx.verify_mode = ssl.CERT_OPTIONAL
        return ctx

    def issue_client_cert(self, public_key: ec.EllipticCurvePublicKey, device_id: str) -> tuple[str, str]:
        """A client certificate for a phone's key. Returns (PEM, fingerprint hex)."""
        ca_key = _load_key(self.ca_key_path)
        ca_cert = x509.load_pem_x509_certificate(self.ca_cert_path.read_bytes())
        cert = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, device_id)]))
                .issuer_name(ca_cert.subject).public_key(public_key).serial_number(x509.random_serial_number())
                .not_valid_before(_now() - dt.timedelta(days=1)).not_valid_after(_now() + dt.timedelta(days=365 * CLIENT_YEARS))
                .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
                .sign(ca_key, hashes.SHA256()))
        return cert.public_bytes(serialization.Encoding.PEM).decode(), fingerprint(cert.public_bytes(serialization.Encoding.DER))

    def ca_pem(self) -> str:
        return self.ca_cert_path.read_text()
