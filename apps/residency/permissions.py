from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.residency.models import (
    ApplicationStatusLog,
    HousingApplication,
    Residency,
)
from apps.users.services import is_commandant, is_student


def is_active_user(request: Request) -> bool:
    user = request.user
    return bool(user.is_authenticated and user.is_active)


class IsApplicationOwner(BasePermission):
    """Allow students to access their own applications."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        return is_active_user(request) and is_student(request.user)

    def has_object_permission(
        self,
        request: Request,
        view: APIView,
        obj: HousingApplication,
    ) -> bool:
        return self.has_permission(request, view) and obj.student_id == request.user.pk


class IsBuildingCommandantOfApplication(BasePermission):
    """Allow commandants to access applications in their buildings."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        return is_active_user(request) and is_commandant(request.user)

    def has_object_permission(
        self,
        request: Request,
        view: APIView,
        obj: HousingApplication,
    ) -> bool:
        return (
            self.has_permission(request, view)
            and obj.preferred_building.commandant_id == request.user.pk
        )


class IsResidencyOwner(BasePermission):
    """Allow students to read their own residency records."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        return (
            is_active_user(request)
            and is_student(request.user)
            and request.method in SAFE_METHODS
        )

    def has_object_permission(
        self,
        request: Request,
        view: APIView,
        obj: Residency,
    ) -> bool:
        return self.has_permission(request, view) and obj.student_id == request.user.pk


class IsBuildingCommandantOfResidency(BasePermission):
    """Allow commandants to access residencies in managed buildings."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        return is_active_user(request) and is_commandant(request.user)

    def has_object_permission(
        self,
        request: Request,
        view: APIView,
        obj: Residency,
    ) -> bool:
        building = obj.bed.room.floor.building
        return (
            self.has_permission(request, view)
            and building.commandant_id == request.user.pk
        )


class CanViewApplicationStatusLog(BasePermission):
    """Allow authorized users to read application status history."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        return (
            is_active_user(request)
            and request.method in SAFE_METHODS
            and (is_student(request.user) or is_commandant(request.user))
        )

    def has_object_permission(
        self,
        request: Request,
        view: APIView,
        obj: ApplicationStatusLog,
    ) -> bool:
        if not self.has_permission(request, view):
            return False

        application = obj.application

        if is_student(request.user):
            return application.student_id == request.user.pk

        return application.preferred_building.commandant_id == request.user.pk
