import logging
from collections.abc import Callable

from django.http import HttpRequest, HttpResponse
from django.utils import translation

from apps.abstracts.rate_limit import CacheUnavailable
from apps.users.models import User
from apps.users.redis_access import(
    cached_preferred_language,
    remember_preferred_language,
)

logger = logging.getLogger(__name__)


class PreferredLanguageMiddleware:

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest):
        language = self._language_for(request)
        translation.activate(language)
        request.LANGUAGE_CODE = language
        try:
            return self.get_response(request)
        finally:
            translation.deactivate()

    def _language_for(self, request: HttpRequest) -> str:
        user = getattr(request, "user", None)
        if not getattr(user, "is_authenticated", False):
            return User.DEFAULT_LANGUAGE
        if not isinstance(user, User):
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