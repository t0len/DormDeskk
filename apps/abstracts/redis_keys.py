from apps.abstracts.constants import (
    KEY_SEPARATOR,
    LANGUAGE_KEY_PREFIX,
    OTP_KEY_PREFIX,
    PROFILE_REMINDER_KEY_PREFIX,
    RATE_LIMIT_KEY_PREFIX,
    TOKEN_KEY_PREFIX,
)


def build_key(*parts: object) -> str:
    """
    Build a Redis key by joining the provided parts with the defined separator.
    """
    return KEY_SEPARATOR.join(str(part) for part in parts)


def otp_key(user_id: int) -> str:
    """
    Generate a Redis key for storing OTPs for a specific user.
    """
    return build_key(OTP_KEY_PREFIX, user_id)


def token_key(jti: str) -> str:
    """
    Generate a Redis key for storing tokens for a specific user.
    """
    return build_key(TOKEN_KEY_PREFIX, jti)


def language_key(user_id: int) -> str:
    """
    Generate a Redis key for storing language-specific data.
    """
    return build_key(LANGUAGE_KEY_PREFIX, user_id)


def rate_limit_key(scope: str, identity: str, view_name: str) -> str:
    """
    Generate a Redis key for storing rate limit data
    for a specific scope and identifier.
    """
    return build_key(RATE_LIMIT_KEY_PREFIX, scope, identity, view_name)


def profile_reminder_key(user_id: int) -> str:
    """
    Generate a Redis key for storing profile reminder data for a specific user.
    """
    return build_key(PROFILE_REMINDER_KEY_PREFIX, user_id)
