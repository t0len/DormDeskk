from rest_framework.request import Request
from rest_framework.views import APIView

from apps.abstracts.permissions import ManagedBuildingPermission, RolePermission
from apps.housing.models import Building
from apps.tickets.models import Ticket
from apps.users.services import is_student


class IsTicketAuthor(RolePermission):
    role_checks = (is_student,)

    def has_permission(self, request: Request, view: APIView) -> bool:
        return super().has_permission(request, view)

    def has_object_permission(
        self,
        request: Request,
        view: APIView,
        obj: Ticket,
    ) -> bool:
        return self.has_permission(request, view) and obj.author_id == request.user.pk


class IsCommandantOfTicketBuilding(ManagedBuildingPermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        return super().has_permission(request, view)

    def has_object_permission(
        self,
        request: Request,
        view: APIView,
        obj: Ticket,
    ) -> bool:
        return super().has_object_permission(request, view, obj)

    def get_building(self, obj: Ticket) -> Building:
        return obj.residency.bed.room.floor.building
