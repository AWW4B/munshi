from munshi_cloud.api import RateLimiter
from munshi_cloud.shared_state import RedisLimiter, redis_url


class FakePipeline:
    def __init__(self, redis):
        self.redis, self.ops = redis, []

    def zremrangebyscore(self, name, lo, hi):
        self.ops.append(("zremrangebyscore", name, lo, hi))

    def zadd(self, name, mapping):
        self.ops.append(("zadd", name, mapping))

    def zcard(self, name):
        self.ops.append(("zcard", name))

    def expire(self, name, seconds):
        self.ops.append(("expire", name, seconds))

    async def execute(self):
        if self.redis.down:
            raise ConnectionError("redis is down")
        return [getattr(self.redis, op[0])(*op[1:]) for op in self.ops]


class FakeRedis:
    """Just enough of a sorted-set Redis for the limiter. Real-Redis behaviour is covered by the integration run (see the task report)."""

    def __init__(self):
        self.sets, self.expiries, self.down = {}, {}, False

    def pipeline(self, transaction=True):
        return FakePipeline(self)

    def zremrangebyscore(self, name, lo, hi):
        z = self.sets.setdefault(name, {})
        for member in [m for m, score in z.items() if lo <= score <= hi]:
            del z[member]

    def zadd(self, name, mapping):
        self.sets.setdefault(name, {}).update(mapping)

    def zcard(self, name):
        return len(self.sets.get(name, {}))

    def expire(self, name, seconds):
        self.expiries[name] = seconds

    async def zrem(self, name, member):
        if self.down:
            raise ConnectionError("redis is down")
        self.sets.get(name, {}).pop(member, None)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


async def test_limit_is_enforced_across_processes():
    redis, clock = FakeRedis(), Clock()
    a = RedisLimiter(redis, RateLimiter(), clock=clock)
    b = RedisLimiter(redis, RateLimiter(), clock=clock)      # a second API process sharing the same Redis
    results = [await (a if i % 2 else b).allow("login:1.2.3.4", 5, 60) for i in range(8)]
    assert results == [True] * 5 + [False] * 3


async def test_refused_attempts_do_not_extend_the_lockout():
    redis, clock = FakeRedis(), Clock()
    limiter = RedisLimiter(redis, RateLimiter(), clock=clock)
    for _ in range(3):
        assert await limiter.allow("k", 3, 60)
    for _ in range(50):
        assert not await limiter.allow("k", 3, 60)           # hammering while locked out
    assert redis.zcard("rl:k") == 3
    clock.now += 61
    assert await limiter.allow("k", 3, 60)                    # the window slid past the original three


async def test_keys_are_independent_and_expire():
    redis, clock = FakeRedis(), Clock()
    limiter = RedisLimiter(redis, RateLimiter(), clock=clock)
    assert await limiter.allow("a", 1, 60) and not await limiter.allow("a", 1, 60)
    assert await limiter.allow("b", 1, 60)
    assert redis.expiries["rl:a"] == 61                       # idle keys disappear on their own


async def test_outage_falls_back_to_the_local_limiter_and_recovers():
    redis, clock = FakeRedis(), Clock()
    limiter = RedisLimiter(redis, RateLimiter(), clock=clock)
    redis.down = True
    assert [await limiter.allow("x", 2, 60) for _ in range(4)] == [True, True, False, False]   # still limited, per process
    redis.down = False
    assert await limiter.allow("y", 1, 60) and not await limiter.allow("y", 1, 60)


def test_redis_url_is_read_from_the_environment():
    assert redis_url({}) == "" and redis_url({"MUNSHI_REDIS_URL": " rediss://cache:6379/0 "}) == "rediss://cache:6379/0"


async def test_limiter_and_relay_work_against_fakeredis_semantics():
    """The same logic against fakeredis, which follows real Redis command semantics more closely than the stand-ins above."""
    import pytest

    fakeredis = pytest.importorskip("fakeredis")
    client = fakeredis.FakeAsyncRedis(decode_responses=True)
    limiter = RedisLimiter(client, RateLimiter())
    assert [await limiter.allow("k", 3, 60) for _ in range(5)] == [True, True, True, False, False]
    assert await client.zcard("rl:k") == 3 and 0 < await client.ttl("rl:k") <= 61
    await client.aclose()
