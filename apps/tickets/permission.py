from apps.abstracts.permissions import RolePermission, ManagedBuildingPermission

from apps.users.services import is_student

class isTicketAuthor(RolePermission):
    role_checks = (is_student,)

    def has_permisson(self, request, view):
        return super().has_permission(request, view)

    def has_object_permission(self, request, view, obj):
        return is_student(request.user) and obj.author_id == request.user.pk


class IsCommandantOfTicketBuilding(ManagedBuildingPermission):
    def has_permission(self, request, view):
        return super().has_permission(request, view)

    def has_object_permission(self, request, view, obj):
        return super().has_object_permission(request, view, obj)

    def get_building(self, obj):
        return obj.residency.bed.room.floor.building

    