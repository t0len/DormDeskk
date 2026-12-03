import logging
from collections.abc import Callable
from typing import Any

from django.core.cache import cache
from django.utils import timezone
from redis.exceptions import RedisError

from apps.abstracts.redis_keys import build_key
from apps.passes.constants import (
    BUILDING_KEY_PART,
    CACHE_DATE_FIELD,
    CACHE_ROWS_FIELD,
    PASSES_KEY_PREFIX,
    TODAY_CACHE_TTL_SECONDS,
    TODAY_KEY_PART,
)

logger = logging.getLogger(__name__)

PassRows = list[dict[str, Any]]


def today_passes_key(building_id: int) -> str:
    return build_key(
        PASSES_KEY_PREFIX,
        BUILDING_KEY_PART,
        building_id,
        TODAY_KEY_PART,
    )


def get_today_passes(
    building_id: int,
    load: Callable[[int], PassRows],
) -> PassRows:
    key = today_passes_key(building_id)
    today = timezone.localdate().isoformat()

    try:
        cached = cache.get(key)
    except RedisError:
        logger.warning(
            "Redis is unavailable, today's passes are read from the DB"
        )
        return load(building_id)

    if isinstance(cached, dict) and cached.get(CACHE_DATE_FIELD) == today:
        return cached[CACHE_ROWS_FIELD]

    rows = load(building_id)

    try:
        cache.set(
            key,
            {
                CACHE_DATE_FIELD: today,
                CACHE_ROWS_FIELD: rows,
            },
            timeout=TODAY_CACHE_TTL_SECONDS,
        )
    except RedisError:
        logger.warning(
            "Redis is unavailable, today's passes were not cached"
        )

    return rows


def invalidate_today_passes(building_id: int) -> None:
    try:
        cache.delete(today_passes_key(building_id))
    except RedisError:
        logger.warning(
            "Redis is unavailable, building %s was not invalidated",
            building_id,
        )
