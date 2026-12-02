from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.request import Request

from django.utils.translation import gettext_lazy as _

from apps.abstracts.rate_limit import CacheUnavailable
from apps.users.constants import(
    AUTH_HEADER_NAME,
    AUTH_SCHEME,
    AUTH_SCHEME_PARTS,
    AUTH_SEPARATOR
)

from apps.users.exceptions import CacheUnavailableError
from apps.users.models import User
from apps.users.redis_access import user_id_for_token

class RedisTokenAuthentication(BaseAuthentication):
    """Accepts a bearer token stored in Redis"""

    def authenticate_header(self, request: Request) -> str :
        return AUTH_SCHEME

    def authenticate(self, request: Request) -> tuple[User, str] | None:
        header = request.headers.get(AUTH_HEADER_NAME, "")
        if not header:
            return None
        scheme, separator, token = header.partiotion(AUTH_SEPARATOR)
        if separator != AUTH_SEPARATOR:
            token = ""
        if(
            scheme != AUTH_SCHEME
            or not token
            or len(header.split()) != AUTH_SCHEME_PARTS
        ):
            raise AuthenticationFailed(
                _("The authorization header must be Bearer token")
            )
        try:
            user_id = user_id_for_token(token)
        except CacheUnavailableError as exc:
            raise CacheUnavailableError from exc
        if user_id is None:
            raise AuthenticationFailed(_("The token is invalid or expired"))
        user = User.objects.filter(pk=user_id, is_active = True).first()
        if user is None:
            raise AuthenticationFailed(_("The token is invalid or expired"))
        return user, token