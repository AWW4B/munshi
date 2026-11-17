"""Device identity: enrolment, pairing, revocation (product plan M2, docs/product-plan/05 and 06 section 4).

A device is an installation of Munshi Desktop or Munshi Mobile that holds a private key which cannot be exported. The server knows
only the public key. Everything a device does is proved with a signature from that key (see auth.py), so a copied URL, QR code, shop
id, device id, username/password, session token or captured request is not enough to act as the device.

Device authentication and user authentication are separate checks. A request from a device can act for a user only if BOTH are
valid: the device (active, belongs to the shop, proof fresh and signed) and the user (active, same tenant, session bound to that
very device).
"""

from __future__ import annotations

import hashlib
import json
import secrets
import time
import uuid

from .. import entitlements
from ..security import hash_token
from . import jose

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, shop_id TEXT NOT NULL REFERENCES shops(id), kind TEXT NOT NULL CHECK (kind IN ('desktop','mobile')),
    label TEXT, platform TEXT, app_version TEXT, key_thumbprint TEXT NOT NULL UNIQUE, public_jwk TEXT NOT NULL,
    key_protection TEXT NOT NULL DEFAULT 'unverified', status TEXT NOT NULL CHECK (status IN ('pending','active','suspended','revoked')),
    enrolled_by TEXT, approved_by TEXT, created_at REAL NOT NULL, approved_at REAL, last_seen_at REAL, revoked_at REAL, revoke_reason TEXT);
CREATE INDEX IF NOT EXISTS devices_shop ON devices(shop_id, status);
CREATE UNIQUE INDEX IF NOT EXISTS devices_one_desktop ON devices(shop_id) WHERE kind = 'desktop' AND status IN ('pending','active','suspended');
CREATE TABLE IF NOT EXISTS device_pairings (
    id TEXT PRIMARY KEY, shop_id TEXT NOT NULL, desktop_device_id TEXT NOT NULL, code_hash TEXT NOT NULL, label TEXT, expires_at REAL NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0, claimed_device_id TEXT, status TEXT NOT NULL CHECK (status IN ('open','claimed','approved','rejected','expired','burned')),
    created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS device_sessions (token_hash TEXT PRIMARY KEY, device_id TEXT NOT NULL REFERENCES devices(id));
CREATE TABLE IF NOT EXISTS device_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, tenant_id TEXT, shop_id TEXT, device_id TEXT, kind TEXT NOT NULL, detail TEXT);
CREATE INDEX IF NOT EXISTS device_events_time ON device_events(at);
"""

PAIRING_TTL_S, MAX_PAIRING_ATTEMPTS = 300, 5
PROOF_WINDOW_S, REPLAY_TTL_S = 60, 150
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTVWXYZ23456789"
_CONSONANTS, _VOWELS = "bdfgjklmnprstvzh", "aeou"
KEY_PROTECTIONS = ("tpm", "strongbox", "tee", "software", "unverified")


class DeviceError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def verification_words(thumbprint: str, count: int = 3) -> str:
    """Pronounceable words derived from the device key. The owner compares them on both screens before approving a phone."""
    digest = hashlib.sha256(("munshi-pairing:" + thumbprint).encode()).digest()
    words = []
    for i in range(count):
        n = int.from_bytes(digest[i * 2:i * 2 + 2], "big") % 4096
        words.append(_CONSONANTS[n >> 8] + _VOWELS[(n >> 6) & 3] + _CONSONANTS[(n >> 2) & 15] + _VOWELS[n & 3])
    return "-".join(words)


class ReplayCache:
    """Remembers proof ids for a short time. In-process by default; shared_state wires a Redis-backed one for several processes."""

    def __init__(self, clock=time.time):
        self._seen: dict[str, float] = {}
        self._clock = clock

    async def first_use(self, jti: str, ttl_s: int = REPLAY_TTL_S) -> bool:
        now = self._clock()
        if len(self._seen) > 50_000:
            self._seen = {k: v for k, v in self._seen.items() if v > now}
        if self._seen.get(jti, 0) > now:
            return False
        self._seen[jti] = now + ttl_s
        return True


class RedisReplayCache:
    def __init__(self, client, fallback: ReplayCache, prefix: str = "jti:"):
        self.client, self.fallback, self.prefix = client, fallback, prefix

    async def first_use(self, jti: str, ttl_s: int = REPLAY_TTL_S) -> bool:
        try:
            return bool(await self.client.set(self.prefix + jti, "1", nx=True, ex=ttl_s))
        except Exception:  # noqa: BLE001 - Redis down: fall back to this process's memory rather than refusing every device
            return await self.fallback.first_use(jti, ttl_s)


class DeviceService:
    def __init__(self, store, replay: ReplayCache | None = None, attestation: str = "none"):
        self.store, self.replay, self.attestation = store, replay or ReplayCache(), attestation
        store.extend(SCHEMA)
        entitlements.install(store)

    # ---------------------------------------------------------------- helpers
    def event(self, kind: str, device: dict | None = None, detail: dict | None = None, tenant_id: str | None = None, shop_id: str | None = None) -> None:
        with self.store._tx() as c:
            c.execute("INSERT INTO device_events (at, tenant_id, shop_id, device_id, kind, detail) VALUES (?,?,?,?,?,?)",
                      (time.time(), tenant_id or (device or {}).get("tenant_id"), shop_id or (device or {}).get("shop_id"), (device or {}).get("id"), kind, json.dumps(detail or {})))

    def device(self, device_id: str, tenant_id: str | None = None) -> dict | None:
        row = self.store._one("SELECT * FROM devices WHERE id = ?" + (" AND tenant_id = ?" if tenant_id else ""), (device_id, tenant_id) if tenant_id else (device_id,))
        return row

    def by_thumbprint(self, thumbprint: str) -> dict | None:
        return self.store._one("SELECT * FROM devices WHERE key_thumbprint = ?", (thumbprint,))

    def public(self, row: dict) -> dict:
        return {k: row[k] for k in ("id", "kind", "label", "platform", "app_version", "key_protection", "status", "created_at", "approved_at", "last_seen_at", "revoked_at", "revoke_reason")} | \
               {"verification_words": verification_words(row["key_thumbprint"])}

    def list_devices(self, shop_id: str) -> list[dict]:
        return [self.public(r) for r in self.store._all("SELECT * FROM devices WHERE shop_id = ? ORDER BY created_at", (shop_id,))]

    def _check_key(self, jwk, key_protection: str) -> tuple[str, str]:
        try:
            jose.key_from_jwk(jwk)
        except jose.JoseError as exc:
            raise DeviceError(400, "bad_key", str(exc)) from None
        if key_protection not in KEY_PROTECTIONS:
            raise DeviceError(400, "bad_key", "Unknown key protection level.")
        if self.attestation == "required" and key_protection in ("software", "unverified"):
            raise DeviceError(403, "attestation_required", "This server requires a hardware-protected device key.")
        return jose.thumbprint(jwk), key_protection

    # ---------------------------------------------------------------- desktop enrolment
    def enroll_desktop(self, *, user: dict, shop: dict, jwk: dict, label: str, platform: str, app_version: str, key_protection: str, replace: bool = False) -> dict:
        if not entitlements.allowed(self.store, "desktop", user["tenant_id"], shop["id"]):
            raise DeviceError(403, "feature_disabled", "Desktop is turned off for this shop. Please contact Munshi support.")
        thumbprint, protection = self._check_key(jwk, key_protection)
        if self.by_thumbprint(thumbprint):
            raise DeviceError(409, "key_in_use", "This device key is already registered.")
        existing = self.store._one("SELECT * FROM devices WHERE shop_id = ? AND kind = 'desktop' AND status IN ('pending','active','suspended')", (shop["id"],))
        if existing and not replace:
            raise DeviceError(409, "desktop_exists", "This shop already has a desktop. Replace it only if the old computer is gone.")
        now, device_id = time.time(), "dev_" + uuid.uuid4().hex[:16]
        with self.store._tx() as c:
            if existing:
                c.execute("UPDATE devices SET status = 'revoked', revoked_at = ?, revoke_reason = 'replaced by a new desktop' WHERE id = ?", (now, existing["id"]))
                c.execute("DELETE FROM device_sessions WHERE device_id = ?", (existing["id"],))
            c.execute("INSERT INTO devices (id, tenant_id, shop_id, kind, label, platform, app_version, key_thumbprint, public_jwk, key_protection, status, enrolled_by, approved_by, created_at, approved_at) "
                      "VALUES (?,?,?,'desktop',?,?,?,?,?,?,'active',?,?,?,?)",
                      (device_id, shop["tenant_id"], shop["id"], str(label)[:80], str(platform)[:40], str(app_version)[:20], thumbprint, json.dumps(jwk, sort_keys=True), protection, user["id"], user["id"], now, now))
        self.store.audit("device.enroll", {"device_id": device_id, "kind": "desktop", "replaced": existing["id"] if existing else None, "key_protection": protection}, actor_id=user["id"], tenant_id=shop["tenant_id"])
        return self.public(self.device(device_id))

    # ---------------------------------------------------------------- phone pairing
    def start_pairing(self, *, desktop: dict, user: dict, label: str = "") -> dict:
        limit = entitlements.limit(self.store, "max_mobile_devices", desktop["tenant_id"], desktop["shop_id"])
        active = self.store._one("SELECT COUNT(*) AS n FROM devices WHERE shop_id = ? AND kind = 'mobile' AND status IN ('pending','active','suspended')", (desktop["shop_id"],))["n"]
        if not entitlements.allowed(self.store, "mobile", desktop["tenant_id"], desktop["shop_id"]):
            raise DeviceError(403, "feature_disabled", "Mobile is turned off for this shop. Please contact Munshi support.")
        if limit is not None and active >= limit:
            raise DeviceError(403, "device_limit", f"This shop can have {limit} phones. Remove one first.")
        code = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))
        pairing_id, now = "pair_" + uuid.uuid4().hex[:16], time.time()
        with self.store._tx() as c:
            c.execute("UPDATE device_pairings SET status = 'expired' WHERE shop_id = ? AND status IN ('open','claimed')", (desktop["shop_id"],))      # one live pairing per shop
            c.execute("INSERT INTO device_pairings (id, shop_id, desktop_device_id, code_hash, label, expires_at, status, created_at) VALUES (?,?,?,?,?,?,'open',?)",
                      (pairing_id, desktop["shop_id"], desktop["id"], hash_token(code), str(label)[:80], now + PAIRING_TTL_S, now))
        self.store.audit("pairing.start", {"pairing_id": pairing_id}, actor_id=user["id"], tenant_id=desktop["tenant_id"])
        return {"pairing_id": pairing_id, "code": code, "expires_at": now + PAIRING_TTL_S}

    def claim_pairing(self, *, pairing_id: str, code: str, jwk: dict, platform: str, app_version: str, key_protection: str) -> dict:
        """Called by the phone, which has no identity yet. Wrong codes count against the pairing and burn it after five."""
        thumbprint, protection = self._check_key(jwk, key_protection)
        now = time.time()
        failure: DeviceError | None = None
        generic = DeviceError(400, "pairing_invalid", "That pairing code is not valid. Ask for a new one on the computer.")
        device_id = "dev_" + uuid.uuid4().hex[:16]
        # Failures are recorded and raised AFTER the transaction: raising inside it would roll back the attempt counter.
        with self.store._tx() as c:
            row = c.execute("SELECT * FROM device_pairings WHERE id = ?", (pairing_id,)).fetchone()
            if row is None or row["status"] != "open" or row["expires_at"] < now:
                failure = generic
            elif not secrets.compare_digest(row["code_hash"], hash_token(str(code).strip().upper().replace("-", ""))):
                attempts = row["attempts"] + 1
                c.execute("UPDATE device_pairings SET attempts = ?, status = ? WHERE id = ?", (attempts, "burned" if attempts >= MAX_PAIRING_ATTEMPTS else "open", pairing_id))
                failure = generic
            elif c.execute("SELECT 1 FROM devices WHERE key_thumbprint = ?", (thumbprint,)).fetchone():
                failure = DeviceError(409, "key_in_use", "This device key is already registered.")
            else:
                desktop = c.execute("SELECT * FROM devices WHERE id = ? AND status = 'active'", (row["desktop_device_id"],)).fetchone()
                if desktop is None:
                    failure = generic
                else:
                    c.execute("INSERT INTO devices (id, tenant_id, shop_id, kind, label, platform, app_version, key_thumbprint, public_jwk, key_protection, status, created_at) VALUES (?,?,?,'mobile',?,?,?,?,?,?,'pending',?)",
                              (device_id, desktop["tenant_id"], row["shop_id"], row["label"] or "Phone", str(platform)[:40], str(app_version)[:20], thumbprint, json.dumps(jwk, sort_keys=True), protection, now))
                    c.execute("UPDATE device_pairings SET status = 'claimed', claimed_device_id = ? WHERE id = ?", (device_id, pairing_id))
        if failure:
            raise failure
        device = self.device(device_id)
        self.event("pairing.claimed", device)
        return {"device_id": device_id, "pairing_id": pairing_id, "status": "pending", "verification_words": verification_words(thumbprint)}

    def open_pairing_for_code(self, code: str) -> str | None:
        """The open, unexpired pairing whose code this is (codes are 8 characters from a 30-letter alphabet, live 5 minutes, and claims are
        rate limited per address, so guessing one is not practical)."""
        row = self.store._one("SELECT id FROM device_pairings WHERE code_hash = ? AND status = 'open' AND expires_at > ?",
                              (hash_token(str(code).strip().upper().replace("-", "")), time.time()))
        return row["id"] if row else None

    def pairing_status(self, pairing_id: str, device: dict) -> dict:
        row = self.store._one("SELECT * FROM device_pairings WHERE id = ? AND claimed_device_id = ?", (pairing_id, device["id"]))
        if row is None:
            raise DeviceError(404, "not_found", "Pairing not found.")
        return {"status": row["status"], "device_status": device["status"]}

    def pending_for_shop(self, shop_id: str) -> list[dict]:
        rows = self.store._all("SELECT p.id AS pairing_id, d.* FROM device_pairings p JOIN devices d ON d.id = p.claimed_device_id WHERE p.shop_id = ? AND p.status = 'claimed' AND d.status = 'pending'", (shop_id,))
        return [{"pairing_id": r["pairing_id"], **self.public(r)} for r in rows]

    def decide_pairing(self, *, pairing_id: str, desktop: dict, user: dict, approve: bool) -> dict:
        with self.store._tx() as c:
            row = c.execute("SELECT * FROM device_pairings WHERE id = ? AND shop_id = ? AND status = 'claimed'", (pairing_id, desktop["shop_id"])).fetchone()
            if row is None:
                raise DeviceError(404, "not_found", "There is no phone waiting for approval.")
            now = time.time()
            if approve and row["expires_at"] + 300 < now:        # an approval window slightly longer than the code's life, so a slow owner is not punished
                raise DeviceError(400, "expired", "This pairing expired. Start again.")
            c.execute("UPDATE device_pairings SET status = ? WHERE id = ?", ("approved" if approve else "rejected", pairing_id))
            if approve:
                c.execute("UPDATE devices SET status = 'active', approved_by = ?, approved_at = ? WHERE id = ?", (user["id"], now, row["claimed_device_id"]))
            else:
                c.execute("UPDATE devices SET status = 'revoked', revoked_at = ?, revoke_reason = 'pairing rejected' WHERE id = ?", (now, row["claimed_device_id"]))
        device = self.device(row["claimed_device_id"])
        self.store.audit("pairing.approve" if approve else "pairing.reject", {"pairing_id": pairing_id, "device_id": device["id"]}, actor_id=user["id"], tenant_id=desktop["tenant_id"])
        return self.public(device)

    # ---------------------------------------------------------------- lifecycle
    def set_status(self, device: dict, status: str, actor_id: str | None, reason: str = "") -> dict:
        if status not in ("active", "suspended", "revoked"):
            raise DeviceError(400, "bad_status", "Unknown status.")
        if device["status"] == "revoked":
            raise DeviceError(409, "revoked", "A revoked device cannot be changed. Pair it again as a new device.")
        now = time.time()
        with self.store._tx() as c:
            c.execute("UPDATE devices SET status = ?, revoked_at = ?, revoke_reason = ? WHERE id = ?", (status, now if status == "revoked" else None, reason[:200] if status != "active" else None, device["id"]))
            if status != "active":
                c.execute("DELETE FROM device_sessions WHERE device_id = ?", (device["id"],))        # sessions bound to the device die with its trust
        self.store.audit(f"device.{status}", {"device_id": device["id"], "reason": reason[:200]}, actor_id=actor_id, tenant_id=device["tenant_id"])
        return self.public(self.device(device["id"]))

    # ---------------------------------------------------------------- user sessions bound to a device
    def create_session(self, user_id: str, device: dict) -> str:
        token = self.store.create_session(user_id)
        with self.store._tx() as c:
            c.execute("INSERT INTO device_sessions (token_hash, device_id) VALUES (?,?)", (hash_token(token), device["id"]))
        return token

    def bind_session(self, token: str, device: dict) -> None:
        """Tie a session created by the normal sign-in to the device it was created on (the shop server's Wi-Fi sign-in)."""
        with self.store._tx() as c:
            c.execute("INSERT INTO device_sessions (token_hash, device_id) VALUES (?,?)", (hash_token(token), device["id"]))

    def session_user(self, token: str, device: dict) -> dict | None:
        """The user behind `token`, only if that session was created on THIS device and the user still belongs to the device's tenant."""
        if not token:
            return None
        bound = self.store._one("SELECT 1 AS x FROM device_sessions WHERE token_hash = ? AND device_id = ?", (hash_token(token), device["id"]))
        user = self.store.session_user(token) if bound else None
        return user if user and user["tenant_id"] == device["tenant_id"] else None

    def touch(self, device: dict) -> None:
        if time.time() - (device["last_seen_at"] or 0) > 60:
            with self.store._tx() as c:
                c.execute("UPDATE devices SET last_seen_at = ? WHERE id = ?", (time.time(), device["id"]))
