"""Compact JWS (ES256) and JWK thumbprints for device proofs. Only what the device protocol needs; no general JOSE support, and
`alg` is fixed to ES256 so an attacker cannot ask the server to verify with a weaker algorithm (or with `none`)."""

from __future__ import annotations

import base64
import hashlib
import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature, encode_dss_signature

ALG = "ES256"


class JoseError(ValueError):
    """The message is safe to show to a client."""


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(text: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (ValueError, TypeError):
        raise JoseError("Malformed token.") from None


def public_jwk(key: ec.EllipticCurvePublicKey) -> dict:
    numbers = key.public_numbers()
    return {"kty": "EC", "crv": "P-256", "x": b64u(numbers.x.to_bytes(32, "big")), "y": b64u(numbers.y.to_bytes(32, "big"))}


def key_from_jwk(jwk) -> ec.EllipticCurvePublicKey:
    """Strict: a P-256 public key and nothing else (no private parameters, no other curve, no unknown members)."""
    if not isinstance(jwk, dict) or set(jwk) != {"kty", "crv", "x", "y"} or jwk["kty"] != "EC" or jwk["crv"] != "P-256":
        raise JoseError("The device key must be an EC P-256 public key.")
    try:
        x, y = unb64u(jwk["x"]), unb64u(jwk["y"])
        if len(x) != 32 or len(y) != 32:
            raise ValueError
        return ec.EllipticCurvePublicNumbers(int.from_bytes(x, "big"), int.from_bytes(y, "big"), ec.SECP256R1()).public_key()
    except (ValueError, TypeError):
        raise JoseError("The device key is not a valid P-256 point.") from None


def thumbprint(jwk: dict) -> str:
    """RFC 7638: SHA-256 over the canonical JSON of the required members, base64url."""
    canonical = json.dumps({"crv": jwk["crv"], "kty": jwk["kty"], "x": jwk["x"], "y": jwk["y"]}, separators=(",", ":"), sort_keys=True)
    return b64u(hashlib.sha256(canonical.encode()).digest())


def sign(private_key: ec.EllipticCurvePrivateKey, claims: dict, header: dict | None = None) -> str:
    head = {"alg": ALG, "typ": "munshi-proof", **(header or {})}
    signing_input = b64u(json.dumps(head, separators=(",", ":")).encode()) + "." + b64u(json.dumps(claims, separators=(",", ":")).encode())
    r, s = decode_dss_signature(private_key.sign(signing_input.encode(), ec.ECDSA(hashes.SHA256())))
    return signing_input + "." + b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))


def parse(token: str) -> tuple[dict, dict, bytes, bytes]:
    """Returns (header, claims, signing_input, signature) without verifying anything."""
    parts = token.split(".") if isinstance(token, str) else []
    if len(parts) != 3 or len(token) > 4096:
        raise JoseError("Malformed token.")
    try:
        header, claims = json.loads(unb64u(parts[0])), json.loads(unb64u(parts[1]))
    except ValueError:
        raise JoseError("Malformed token.") from None
    if not isinstance(header, dict) or not isinstance(claims, dict):
        raise JoseError("Malformed token.")
    if header.get("alg") != ALG:
        raise JoseError("Unsupported signature algorithm.")
    return header, claims, (parts[0] + "." + parts[1]).encode(), unb64u(parts[2])


def verify(public_key: ec.EllipticCurvePublicKey, signing_input: bytes, signature: bytes) -> None:
    if len(signature) != 64:
        raise JoseError("Bad signature.")
    try:
        public_key.verify(encode_dss_signature(int.from_bytes(signature[:32], "big"), int.from_bytes(signature[32:], "big")), signing_input, ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        raise JoseError("Bad signature.") from None


def body_hash(body: bytes) -> str:
    return b64u(hashlib.sha256(body).digest())
