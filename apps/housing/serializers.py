from rest_framework import serializers

from apps.housing.models import Building, Floor, Room, Bed


class BuildingSerializer(serializers.ModelSerializer):
    class Meta:
        model = Building
        fields = "__all__"
        read_only_fields = ("commandant", "security")

class FloorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Floor
        fields = "__all__"

    def validate_building(self, building):
        user = self.context["request"].user

        if building.commandant_id != user.id:
            raise serializers.ValidationError(
                "You are not the commandant of this building."
            )
        return building

class RoomSerializer(serializers.ModelSerializer):
    class Meta:
        model = Room
        fields = "__all__"

    def validate_floor (self, floor):
        user = self.context["request"].user

        if floor.building.commandant_id != user.id:
            raise serializers.ValidationError(
                "You are not the commandant of this building."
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
                "You are not the commandant of this building."
            )
        return room

        