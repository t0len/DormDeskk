from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from django.utils.translation import gettext_lazy as _

from apps.passes.models import GuestPass
from apps.users.services import is_commandant, is_security, is_student

def _is_active_user(request: Request) -> bool:
    user = request.user
    return bool(getattr(user, "is_authenticated", False) and user.is_active)

class IsPassOwner(BasePermission):
    message = _("Only the student who ordered the pass can do this.")

    def has_permission(self, request: Request, view: APIView) -> bool:
        return _is_active_user(request) and is_student(request.user)

    def has_object_permission(
        self, request: Request, view: APIView, obj: GuestPass
    ):
        return obj.residency.student_id == request.user.pk

class CanReviewPass(BasePermission):
    message = _("Only the commandant of this building can review the pass.")

    def has_permission(self, request: Request, view: APIView) -> bool:
        return _is_active_user(request) and is_commandant(request.user)

    def has_object_permission(
        self, request: Request, view: APIView, obj: GuestPass
    ):
        return obj.get_building().commandant_id == request.user.pk

class IsSecurityOfPassBuilding(BasePermission):
    message = _("Only the security of this building can see the pass.")

    def has_permission(self, request: Request, view: APIView) -> bool:
        return _is_active_user(request) and is_security(request.user)

    def has_object_permission(
        self, request: Request, view: APIView, obj: GuestPass
    ):
        return obj.get_building().security.filter(pk=request.user.pk).exists()