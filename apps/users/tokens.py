"""Issue and revoke JWT pairs. Revoked ids are kept in Redis as token: {jti}"""

from rest_framework_simplejwt.tokens import RefreshToken, Token

from django.utils import timezone

from apps.abstracts.rate_limit import CacheUnavailable
from apps.users.constants import (
    ACCESS_RESPONSE_KEY,
    JWT_EXPIRATION_CLAIM,
    JWT_ID_CLAIM,
    REFRESH_RESPONSE_KEY,
)
from apps.users.exceptions import CacheUnavailableError
from apps.users.models import User
from apps.users.redis_access import is_jti_revoked, revoke_jti


def issue_token_pair(user: User) -> dict[str, str]:
    """Create an access and a refresh token for the user"""
    refresh = RefreshToken.for_user(user)
    return {
        ACCESS_RESPONSE_KEY: str(refresh.access_token),
        REFRESH_RESPONSE_KEY: str(refresh),
    }


def revoke_token(token: Token) -> None:
    """Put the token's jti into Redis for the rest of its lifetime"""
    expires_at = int(token[JWT_EXPIRATION_CLAIM])
    ttl_seconds = expires_at - int(timezone.now().timestamp())
    try:
        revoke_jti(str(token[JWT_ID_CLAIM]), ttl_seconds)
    except CacheUnavailable as exc:
        raise CacheUnavailableError from exc


def token_is_revoked(token: Token) -> bool:
    """Return whether logout already revoked this token"""
    try:
        return is_jti_revoked(str(token[JWT_ID_CLAIM]))
    except CacheUnavailable as exc:
        raise CacheUnavailableError from exc
