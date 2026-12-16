import logging
from collections.abc import Callable

from django.http import HttpRequest, HttpResponse
from django.utils import translation

from apps.abstracts.rate_limit import CacheUnavailable
from apps.users.models import User
from apps.users.redis_access import (
    cached_preferred_language,
    remember_preferred_language,
)

logger = logging.getLogger(__name__)


def preferred_language_for(user: object) -> str:
    """Language from Redis, then from the user row, english for a guest"""
    if not isinstance(user, User) or not user.is_authenticated:
        return User.DEFAULT_LANGUAGE
    try:
        cached = cached_preferred_language(user)
    except CacheUnavailable:
        logger.warning("Preferred language is unavailable")
        cached = None
    if cached is not None:
        return cached
    language = user.preferred_language
    if language not in User.PreferredLanguage.values:
        language = User.DEFAULT_LANGUAGE
    remember_preferred_language(user)
    return language


def activate_preferred_language(request: HttpRequest, user: object) -> None:
    """Switch the active translation to the user's language"""
    language = preferred_language_for(user)
    translation.activate(language)
    request.LANGUAGE_CODE = language


class PreferredLanguageMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        activate_preferred_language(request, getattr(request, "user", None))
        try:
            return self.get_response(request)
        finally:
            translation.deactivate()
