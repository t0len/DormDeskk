from http import HTTPStatus

from rest_framework.exceptions import APIException

from django.utils.translation import gettext_lazy as _


class CacheUnavailableError(APIException):
    """Redis is down, so the api cannot finish the request"""

    status_code = HTTPStatus.SERVICE_UNAVAILABLE
    default_detail = _("The cache is unavailable.")
    default_code = "cache_unavailable"
