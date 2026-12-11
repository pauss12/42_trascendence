import time
from collections.abc import Callable

import redis
import redis.asyncio as aioredis
from django.conf import settings

_clock: Callable[[], float] = time.time
_client: aioredis.Redis | None = None
_sync_client: redis.Redis | None = None

_COMMON_REDIS_CONFIG = {
    "decode_responses": True,
    "socket_timeout": 1.0,
    "socket_connect_timeout": 1.0,
    "health_check_interval": 30,
}


def get_client() -> aioredis.Redis:
    global _client
    if _client is None:
        redis_url = getattr(settings, "REDIS_URL", "redis://redis:6379/0")
        _client = aioredis.from_url(redis_url, **_COMMON_REDIS_CONFIG)
    return _client


def get_sync_client() -> redis.Redis:
    global _sync_client
    if _sync_client is None:
        redis_url = getattr(settings, "REDIS_URL", "redis://redis:6379/0")
        _sync_client = redis.from_url(redis_url, **_COMMON_REDIS_CONFIG)
    return _sync_client


def reset_client() -> None:
    global _client, _sync_client
    _client = None
    _sync_client = None


def _key(match_id: int, user_id: int) -> str:
    return f"match:{match_id}:presence:{user_id}"


async def touch(match_id: int, user_id: int, conn: str) -> bool:
    ttl = settings.REALTIME["PRESENCE_TTL_SECONDS"]
    now = _clock()
    key = _key(match_id, user_id)

    async with get_client().pipeline(transaction=True) as pipe:
        pipe.zremrangebyscore(key, "-inf", now)
        pipe.zcard(key)
        pipe.zadd(key, {conn: now + ttl})
        pipe.expire(key, ttl)
        results = await pipe.execute()

    before_count = results[1]
    return before_count == 0


async def remove(match_id: int, user_id: int, conn: str) -> bool:
    now = _clock()
    key = _key(match_id, user_id)

    async with get_client().pipeline(transaction=True) as pipe:
        pipe.zrem(key, conn)
        pipe.zremrangebyscore(key, "-inf", now)
        pipe.zcard(key)
        results = await pipe.execute()

    after_count = results[2]
    return after_count == 0


async def is_online(match_id: int, user_id: int) -> bool:
    now = _clock()
    key = _key(match_id, user_id)

    async with get_client().pipeline(transaction=True) as pipe:
        pipe.zremrangebyscore(key, "-inf", now)
        pipe.zcard(key)
        results = await pipe.execute()

    active_count = results[1]
    return active_count > 0


def is_online_sync(match_id: int, user_id: int) -> bool:
    now = _clock()
    key = _key(match_id, user_id)
    client = get_sync_client()

    pipe = client.pipeline()
    pipe.zremrangebyscore(key, "-inf", now)
    pipe.zcard(key)
    results = pipe.execute()

    active_count = results[1]
    return active_count > 0
