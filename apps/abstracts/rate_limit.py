from collections.abc import Callable
from functools import wraps
from http import HTTPStatus
from typing import ParamSpec, TypeVar, cast

from redis.exceptions import RedisError

from django.core.cache import cache
from django.http import HttpRequest, JsonResponse
from django.utils.translation import gettext as _

from apps.abstracts.constants import(
    MIN_RATE_LIMIT,
    RATE_LIMIT_COUNTER_START,
    RATE_LIMIT_PERIODS,
    RATE_LIMIT_REQUEST_MISSING,
    RATE_LIMIT_SCOPE_IP,
    RATE_LIMIT_SCOPE_USER,
    RATE_LIMIT_SCOPE_USER_OR_IP,
    RATE_LIMIT_SCOPES,
    RATE_LIMIT_WINDOW_SECONDS,
    REMOTE_ADDR_META,
    REQUEST_LOOKUP_DEPTH,
    UNKNOWN_CLIENT_IP,
)
from apps.abstracts.redis_keys import rate_limit_key

P = ParamSpec("P")
R = TypeVar("R")

RateLimitScopeName = str
RateLimitPeriodName = str

class CacheUnavailable(Exception):
    """Redis cannot serve a read or a write"""

def rate_limit(
        *,
        scope: RateLimitScopeName,
        limit: int,
        per: RateLimitPeriodName,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """
    limit how often a view may be called for a user, an IP, or either 
    """
    if scope not in RATE_LIMIT_SCOPES:
        allowed = ", ".join(sorted(RATE_LIMIT_SCOPES))
        raise ValueError(f"scope must be one of: {allowed}")
    
    if per not in RATE_LIMIT_PERIODS:
        allowed = ", ".join(sorted(RATE_LIMIT_PERIODS))
        raise ValueError(f"per must be one of: {allowed}")
    if limit < MIN_RATE_LIMIT:
        raise ValueError(f"Rate limit must be at least {MIN_RATE_LIMIT}")
    window_seconds = RATE_LIMIT_WINDOW_SECONDS[per]

    def decorator(view: Callable[P, R]) -> Callable[P, R]:

        view_name = view.__qualname__

        @wraps(view)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R | JsonResponse:

            request = _find_request(args)
            try:
                identity = _identity(request, scope)
            except CacheUnavailable:
                return _cache_down_response()
            if identity is None:
                return _authentication_required_response()
            try:
                allowed_request = _consume(
                    scope, identity, view_name, limit, window_seconds
                )
            except CacheUnavailable:
                return _cache_down_response()
            if not allowed_request:
                return _too_many_response(window_seconds)
            return view(*args, **kwargs)

        return wrapper
    return decorator

def _find_request(args: tuple[object, ...]) -> HttpRequest:
    """
    Find the HttpRequest object in the view's arguments.
    """
    for candidate in args[:REQUEST_LOOKUP_DEPTH]:
        meta = getattr(candidate, "META", None)
        if isinstance(meta, dict) and hasattr(candidate, "user"):
            return cast(HttpRequest, candidate)
    raise ValueError(RATE_LIMIT_REQUEST_MISSING)

def _identity(request: HttpRequest, scope: str) -> str | None:
    """
    Determine the identity of the requester based on the specified scope.
    """
    user = getattr(request, "user", None)
    authenticated = bool(getattr(user, "is_authenticated", False))
    if scope == RATE_LIMIT_SCOPE_USER:
        if not authenticated:
            return None
        return str(user.pk)
    if scope == RATE_LIMIT_SCOPE_IP:
        return _client_ip(request)
    if scope == RATE_LIMIT_SCOPE_USER_OR_IP:
        if authenticated:
            return str(user.pk)
        
        return _client_ip(request)
    return None

def _client_ip(request: HttpRequest) -> str:
    """
    Extract the client's IP address from the request.
    """

    address = request.META.get(REMOTE_ADDR_META, "")

    if not isinstance(address, str) or not address.strip():
        return UNKNOWN_CLIENT_IP
    return address.strip()

def _consume(
    scope: str,
    identity: str,
    view_name: str,
    limit: int,
    window_seconds: int,
) -> bool:
    """
    Consume a rate limit token for the given identity and view.
    """
    key = rate_limit_key(scope, identity, view_name)
    try:
        created = cache.add(key, RATE_LIMIT_COUNTER_START, timeout=window_seconds)
        count = RATE_LIMIT_COUNTER_START if created else cache.incr(key)
    except (RedisError, ValueError) as exc:
        if isinstance(exc, ValueError):
            try:
                cache.set(key, RATE_LIMIT_COUNTER_START, timeout=window_seconds)
            except RedisError as redic_exc:
                raise CacheUnavailable from redic_exc
            return True
        raise CacheUnavailable from exc
    return count <= limit

def _too_many_response(window_seconds: int) -> JsonResponse:
    """
    Return a JSON response indicating that the rate limit has been exceeded.
    """
    response = JsonResponse(
        {"detail": _("Too many requests")} ,
        status=HTTPStatus.TOO_MANY_REQUESTS,
    )
    response["Retry-After"] = str(window_seconds)
    return response

def _authentication_required_response() -> JsonResponse:
    return JsonResponse(
        {"detail": _("Authentication is required for this limit.")},
        status=HTTPStatus.UNAUTHORIZED,
    )

def _cache_down_response() -> JsonResponse:
    return JsonResponse(
        {"detail": _("The cache is unavailable.")},
        status=HTTPStatus.SERVICE_UNAVAILABLE,
    )