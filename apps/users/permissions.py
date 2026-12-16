from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.views import APIView

from django.http import HttpRequest

from apps.users.models import StudentProfile, User
from apps.users.services import is_commandant, is_student


class IsCommandant(BasePermission):
    """Allows only an authenticated commandant"""

    def has_permission(self, request: HttpRequest, view: APIView) -> bool:
        return is_commandant(request.user)

    def has_object_permission(
        self, request: HttpRequest, view: APIView, obj: User
    ) -> bool:
        return is_commandant(request.user)


class IsSelfOrCommandant(BasePermission):
    def has_permission(self, request: HttpRequest, view: APIView) -> bool:
        user = request.user
        return bool(getattr(user, "is_authenticated", False) and user.is_active)

    def has_object_permission(
        self, request: HttpRequest, view: APIView, obj: User
    ) -> bool:
        if is_commandant(request.user):
            return True
        return obj.pk == request.user.pk


class CanManageStudentProfile(BasePermission):
    def has_permission(self, request: HttpRequest, view: APIView) -> bool:
        user = request.user
        if not getattr(user, "is_authenticated", False) or not user.is_active:
            return False
        if request.method in ("POST", "DELETE"):
            return is_commandant(user)
        if request.method in SAFE_METHODS or request.method in ("PUT", "PATCH"):
            return is_student(user) or is_commandant(user)
        return False

    def has_object_permission(
        self, request: HttpRequest, view: APIView, obj: StudentProfile
    ) -> bool:
        if is_commandant(request.user):
            return True
        if request.method == "DELETE" or not is_student(request.user):
            return False
        return obj.user_id == request.user.id
