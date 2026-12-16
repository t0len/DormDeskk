from rest_framework.request import Request
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed
from rest_framework_simplejwt.tokens import Token

from django.utils.translation import gettext_lazy as _

from apps.users.middleware import activate_preferred_language
from apps.users.models import User
from apps.users.tokens import token_is_revoked


class RedisTokenAuthentication(JWTAuthentication):
    """JWT bearer authentication. Tokens revoked by Logout live in Redis"""

    def authenticate(self, request: Request) -> tuple[User, Token] | None:
        result = super().authenticate(request)
        if result is None:
            return None
        user, token = result
        activate_preferred_language(request, user)
        return user, token

    def get_validated_token(self, raw_token: bytes) -> Token:
        token = super().get_validated_token(raw_token)
        if token_is_revoked(token):
            raise AuthenticationFailed(_("The token has been revoked"))
        return token
