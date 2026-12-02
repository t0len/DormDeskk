import secrets

from redis.exceptions import RedisError

from django.core.cache import cache

from apps.abstracts.rate_limit import CacheUnavailable
from apps.abstracts.redis_keys import (
    otp_key, 
    token_key, 
    language_key, 
    profile_reminder_key,
)

from apps.users.constants import(
    LANGUAGE_CACHE_TTL_SECONDS,
    OTP_CODE_LENGTH,
    OTP_DIGIT_BASE,
    OTP_TTL_SECONDS,
    PROFILE_REMINDER_INTERVAL_SECONDS,
    REMINDER_SENT_VALUE,
    TOKEN_BYTES_LENGTH,
    TOKEN_TTL_SECONDS
)
from apps.users.models import User

def remember_preferred_language(user: User) -> None:
    """Store the user's language in redis. A cache outage is ignored"""
    language = user.preferred_language
    if language not in User.PreferredLanguage.values:
        language = User.PreferredLanguage.ENGLISH
    try:
        cache.set(language_key(user.pk), language, timeout=LANGUAGE_CACHE_TTL_SECONDS)
    except RedisError:
        return

def cached_preferred_language(user: User) -> str | None:

    try:
        cached = cache.get(language_key(user.pk))
    except RedisError as exc:
        raise CacheUnavailable from exc
    if cached in User.PreferredLanguage.values:
        return str(cached)
    return None


def issue_token(user: User) -> str:

    token = secrets.token_urlsafe(TOKEN_BYTES_LENGTH)
    try:
        cache.set(token_key(token), user.pk, timeout=TOKEN_TTL_SECONDS)
    except RedisError as exc:
        raise CacheUnavailable from exc
    return token


def revoke_token(token: str) -> None:
    try:
        cache.delete(token_key(token))
    except RedisError as exc:
        raise CacheUnavailable from exc

def user_id_for_token(token: str) -> int | None:

    try:
        user_id = cache.get(token_key(token))
    except RedisError as exc:
        raise CacheUnavailable from exc
    if isinstance(user_id, int):
        return user_id
    return None

def store_otp(user_id: int) -> str:

    code = "".join(
        str(secrets.randbelow(OTP_DIGIT_BASE)) for _ in range(OTP_CODE_LENGTH)
    )
    try:
        cache.set(otp_key(user_id), code, timeout=OTP_TTL_SECONDS)
    except RedisError as exc:
        raise CacheUnavailable from exc
    return code

def verify_otp(user_id: int, code: str) -> bool:

    try:
        stored = cache.get(otp_key(user_id))
    except RedisError as exc:
        raise CacheUnavailable from exc
    if not isinstance(stored, str) or not secrets.compare_digest(stored, code):
        return False
    try:
        cache.delete(otp_key(user_id))
    except RedisError as exc:
        raise CacheUnavailable from exc
    return True

def mark_profile_reminder_sent(user_id: int) -> bool:

    try:
        return bool(
            cache.add(
                profile_reminder_key(user_id),
                REMINDER_SENT_VALUE,
                timeout=PROFILE_REMINDER_INTERVAL_SECONDS
            )
        )

    except RedisError as exc:
        raise CacheUnavailable from exc