"""State shared between several API processes (product plan M1.7, docs/product-plan/03 section 3.8).

MUNSHI_REDIS_URL unset  -> everything stays in-process (development, tests, the single-process pilot)
MUNSHI_REDIS_URL=redis://... or rediss://... -> shared rate limits and cross-process relay of shop queries

Redis holds only ephemeral data: counters, routing entries with a TTL, and in-flight request/response messages. Nothing durable and
no customer data beyond the query spec and result that are being relayed for a few seconds.
"""

from __future__ import annotations

import logging
import os
import time
import uuid

log = logging.getLogger("munshi.redis")


def redis_url(env=None) -> str:
    return (os.environ if env is None else env).get("MUNSHI_REDIS_URL", "").strip()


def connect(url: str):
    """An asyncio Redis client. Imported lazily so the package is only needed where Redis is configured."""
    try:
        import redis.asyncio as aioredis
    except ImportError as exc:  # pragma: no cover - depends on the deployment image
        raise RuntimeError("MUNSHI_REDIS_URL is set but the redis package is not installed.") from exc
    return aioredis.from_url(url, decode_responses=True, socket_timeout=3, socket_connect_timeout=3, health_check_interval=30)


class RedisLimiter:
    """Sliding-window limiter shared by every process. Same interface as api.RateLimiter.

    If Redis is unreachable it falls back to a per-process limiter and logs a warning, instead of refusing every login: the
    limits are weaker for the duration of the outage, the site stays up, and the next successful call returns to shared limits.
    """

    def __init__(self, client, fallback, prefix: str = "rl:", clock=time.time):
        self.client, self.fallback, self.prefix, self.clock = client, fallback, prefix, clock
        self._warned_at = 0.0

    async def allow(self, key: str, limit: int, window_s: float) -> bool:
        now, member = self.clock(), uuid.uuid4().hex
        name = self.prefix + key
        try:
            pipe = self.client.pipeline(transaction=True)
            pipe.zremrangebyscore(name, 0, now - window_s)
            pipe.zadd(name, {member: now})
            pipe.zcard(name)
            pipe.expire(name, int(window_s) + 1)
            _, _, count, _ = await pipe.execute()
        except Exception as exc:  # noqa: BLE001 - any Redis failure degrades to the local limiter
            if now - self._warned_at > 60:
                self._warned_at = now
                log.warning("shared rate limiter unavailable (%s); using the per-process limiter", type(exc).__name__)
            return await self.fallback.allow(key, limit, window_s)
        if count > limit:
            try:
                await self.client.zrem(name, member)   # an attempt that was refused must not extend the lockout
            except Exception:  # noqa: BLE001
                pass
            return False
        return True
