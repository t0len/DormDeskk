from django.utils.translation import gettext_lazy as _

from rest_framework import serializers

from apps.housing.models import Building, Floor, Room, Bed
from apps.users.models import User


class BuildingSerializer(serializers.ModelSerializer):
    class Meta:
        model = Building
        fields = "__all__"
        read_only_fields = ()

    def validate(self, attrs):
        user = self.context["request"].user

        if user.role != User.Role.COMMANDANT:
            raise serializers.ValidationError(
                _("You must be a commandant to create or update a building.")
            )

        commandant = attrs.get("commandant", user)
        if commandant and commandant.role != User.Role.COMMANDANT:
            raise serializers.ValidationError({
                "commandant": _("The commandant must have the role of COMMANDANT.")
            })

        security_users = attrs.get("security", [])
        for security_user in security_users:
            if security_user.role != User.Role.SECURITY:
                raise serializers.ValidationError({
                    "security": _("All security users must have the role of SECURITY.")
                })

        return attrs


class FloorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Floor
        fields = "__all__"

    def validate_building(self, building):
        user = self.context["request"].user

        if building.commandant_id != user.id:
            raise serializers.ValidationError(
                _("You are not the commandant of this building.")
            )
        return building


class RoomSerializer(serializers.ModelSerializer):
    class Meta:
        model = Room
        fields = "__all__"

    def validate_floor(self, floor):
        user = self.context["request"].user

        if floor.building.commandant_id != user.id:
            raise serializers.ValidationError(
                _("You are not the commandant of this building.")
            )
        return floor


class BedSerializer(serializers.ModelSerializer):
    class Meta:
        model = Bed
        fields = "__all__"

    def validate_room(self, room):
        user = self.context["request"].user

        if room.floor.building.commandant_id != user.id:
            raise serializers.ValidationError(
                _("You are not the commandant of this building.")
            )
        return room


class AvailableBedsSerializer(serializers.Serializer):
    building = serializers.IntegerField(required=False)
    date = serializers.DateField(required=True)
    room_type = serializers.ChoiceField(
        choices=["double", "triple", "quad"],
        required=False
    )
    gender = serializers.ChoiceField(
        choices=["male", "female"],
        required=False
    )


class BuildingOccupancySerializer(serializers.Serializer):
    building_id = serializers.IntegerField()
    building_name = serializers.CharField()
    total_beds = serializers.IntegerField()
    occupied_beds = serializers.IntegerField()
    free_beds = serializers.IntegerField()
    out_of_service_beds = serializers.IntegerField()
