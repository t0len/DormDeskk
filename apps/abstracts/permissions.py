from rest_framework.permissions import BasePermission

from apps.users.services import is_commandant

class RolePermission(BasePermission):
    role_checks = ()

    def has_permission(self, request, view):
        return any(check(request.user) for check in self.role_checks)

class ManagedBuildingPermission(RolePermission):
    """Checking for comandant's access to the object of his building

    Example in Housing app:

        class IsBuildingCommandant(ManagedBuildingPermission):
            def has_permission(self, request, view):
                return super().has_permission(request, view)

            def has_object_permission(self, request, view, obj):
                return super().has_object_permission(request, view, obj)

            def get_building(self, obj):
                return obj
    
    """

    role_checks = (is_commandant, )

    def get_building(self, obj):
        raise NotImplementedError

    def has_object_permission(self, request, view, obj):
        building = self.get_building(obj)
        return(
            building is not None
            and is_commandant(request.user)
            and building.commandant_id == request.user.pk
        )