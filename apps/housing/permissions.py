from rest_framework.permissions import BasePermission, SAFE_METHODS

from apps.users.models import User


class IsBuildingCommandant(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == User.Role.COMMANDANT
        )


    def has_object_permission(self, request, view, obj):
        building = self.get_building(obj)

        return (
            building is not None 
            and building.commandant_id == request.user.id
        )

    @staticmethod
    def get_building(obj):
        if hasattr(obj, "commandant_id"):
            return obj
        if hasattr(obj, "building"):
            return obj.building
        if hasattr(obj, "room"):
            return obj.room.floor.building
        if hasattr (obj, "floor"):
            return obj.floor.building

        return None

class IsBuildingSecurity(BasePermission):
    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.role == User.Role.SECURITY
            and request.method in SAFE_METHODS
        )

    def has_object_permission(self, request,view, obj):
        building = IsBuildingCommandant.get_building(obj)

        return (
            building is not None
            and building.security.filter( pk = request.user.pk).exists()
        )

    