from rest_framework import serializers

from django.utils.translation import gettext_lazy as _

from apps.housing.models import Bed, Building, Floor, Room
from apps.users.models import User
from apps.housing.constants import RoomGender, RoomType


class FloorWriteSerializer(serializers.ModelSerializer):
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


class FloorReadSerializer(serializers.ModelSerializer):
    rooms = serializers.PrimaryKeyRelatedField(
        many=True,
        read_only=True,
        source="room",
    )

    class Meta:
        model = Floor
        fields = (
            "id",
            "building",
            "number",
            "rooms",
        )


class BuildingReadSerializer(serializers.ModelSerializer):
    floors = FloorReadSerializer(many=True, read_only=True)
    commandant = serializers.PrimaryKeyRelatedField(read_only=True)
    security = serializers.PrimaryKeyRelatedField(
        many=True,
        read_only=True,
    )

    class Meta:
        model = Building
        fields = (
            "id",
            "name",
            "address",
            "description",
            "is_active",
            "commandant",
            "security",
            "floors",
        )



class BuildingWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Building
        fields = "__all__"

    def validate(self, attrs):
        user = self.context["request"].user

        if user.role != User.Role.COMMANDANT:
            raise serializers.ValidationError(
                _("You must be a commandant to create or update a building.")
            )

        commandant = attrs.get(
            "commandant",
            self.instance.commandant if self.instance else user,
        )

        if commandant and commandant.role != User.Role.COMMANDANT:
            raise serializers.ValidationError(
                {
                    "commandant": _(
                        "The commandant must have the role of COMMANDANT."
                    )
                }
            )

        security_users = attrs.get("security")

        if security_users is None:
            security_users = (
                self.instance.security.all()
                if self.instance
                else []
            )

        for security_user in security_users:
            if security_user.role != User.Role.SECURITY:
                raise serializers.ValidationError(
                    {
                        "security": _(
                            "All security users must have the role of SECURITY."
                        )
                    }
                )

        return attrs


class BedReadSerializer(serializers.ModelSerializer):
    class Meta:
        model = Bed
        fields = (
            "id",
            "room",
            "number",
            "state",
        )


class RoomReadSerializer(serializers.ModelSerializer):
    beds = BedReadSerializer(many=True, read_only=True)

    class Meta:
        model = Room
        fields = (
            "id",
            "floor",
            "number",
            "room_type",
            "gender",
            "beds",
        )


class RoomWriteSerializer(serializers.ModelSerializer):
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


class BedWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Bed
        fields = "__all__"
        read_only_fields = ("state",)

    def validate_room(self, room):
        user = self.context["request"].user

        if room.floor.building.commandant_id != user.id:
            raise serializers.ValidationError(
                _("You are not the commandant of this building.")
            )
        return room



class AvailableBedsSerializer(serializers.Serializer):
    building = serializers.IntegerField(
        required=False,
        min_value=1,
    )
    date = serializers.DateField(required=True)
    room_type = serializers.ChoiceField(
        choices=RoomType.choices,
        required=False,
    )
    gender = serializers.ChoiceField(
        choices=RoomGender.choices,
        required=False,
    )

    def validate_building(self, building_id):
        if not Building.objects.filter(pk=building_id).exists():
            raise serializers.ValidationError(
                _("The selected building does not exist.")
            )

        return building_id



class BuildingOccupancySerializer(serializers.Serializer):
    building_id = serializers.IntegerField()
    building_name = serializers.CharField()
    total_beds = serializers.IntegerField()
    occupied_beds = serializers.IntegerField()
    free_beds = serializers.IntegerField()
    out_of_service_beds = serializers.IntegerField()
