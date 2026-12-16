from rest_framework.request import Request
from rest_framework.views import APIView

from django.utils.translation import gettext_lazy as _

from apps.abstracts.permissions import ManagedBuildingPermission, RolePermission
from apps.housing.models import Building
from apps.passes.models import GuestPass
from apps.users.services import is_commandant, is_security, is_student


class ActiveRolePermission(RolePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        return bool(request.user.is_active) and super().has_permission(request, view)


class IsPassOwner(ActiveRolePermission):
    message = _("Only the student who ordered the pass can do this.")
    role_checks = (is_student,)

    def has_object_permission(
        self, request: Request, view: APIView, obj: GuestPass
    ) -> bool:
        return obj.residency.student_id == request.user.pk


class CanReviewPass(ActiveRolePermission, ManagedBuildingPermission):
    message = _("Only the commandant of this building can review the pass.")
    role_checks = (is_commandant,)

    def get_building(self, obj: GuestPass) -> Building:
        return obj.get_building()


class IsSecurityOfPassBuilding(ActiveRolePermission):
    message = _("Only the security of this building can see the pass.")
    role_checks = (is_security,)

    def has_object_permission(
        self, request: Request, view: APIView, obj: GuestPass
    ) -> bool:
        return obj.get_building().security.filter(pk=request.user.pk).exists()
