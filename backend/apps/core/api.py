from django.core.cache import cache
from django.db import connection
from django.db.utils import OperationalError
from ninja import Router, Schema
from redis.exceptions import RedisError

router = Router()


class HealthOut(Schema):
    status: str
    database: bool
    redis: bool


def check_database() -> bool:
    try:
        connection.ensure_connection()
        return True
    except OperationalError:
        return False


def check_redis() -> bool:
    try:
        cache.set("healthcheck", "ok", timeout=5)
        return cache.get("healthcheck") == "ok"
    except RedisError:
        return False


@router.get("/health/", response={200: HealthOut, 503: HealthOut})
def health_check(request):
    db_ok = check_database()
    redis_ok = check_redis()

    if not db_ok or not redis_ok:
        return 503, HealthOut(status="error", database=db_ok, redis=redis_ok)
    return 200, HealthOut(status="ok", database=True, redis=True)
