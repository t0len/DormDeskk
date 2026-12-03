
from django.db import models
from django.conf import settings
from django.utils.translation import gettext_lazy as _

from apps.abstracts.models import TimeStampedModel
from apps.housing.constants import RoomGender, RoomType, BedState


class Building(TimeStampedModel):
    name = models.CharField(_("Название"), max_length=100)
    address = models.CharField(_("Адрес"), max_length=200)
    description = models.TextField(_("Описание"), blank=True)
    is_active = models.BooleanField(_("Активен"), default=True)
    commandant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="managed_buildings",
        verbose_name=_("Комендант"),
    )
    security = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name="secured_building",
        verbose_name=_("Охрана"),
    )

    class Meta:
        verbose_name = _("Корпус")
        verbose_name_plural = _("Корпуса")

    def __str__(self) -> str:
        return self.name


class Floor(TimeStampedModel):
    building = models.ForeignKey(
        Building,
        on_delete=models.CASCADE,
        related_name="floors",
        verbose_name=_("Корпус"),
    )
    number = models.PositiveSmallIntegerField(_("Номер этажа"))

    class Meta:
        verbose_name = _("Этаж")
        verbose_name_plural = _("Этажи")
        constraints = [
            models.UniqueConstraint(
                fields=["building", "number"],
                name="unique_building_floor",
            )
        ]

    def __str__(self) -> str:
        return f"{self.building.name} - {_('Этаж')} {self.number}"


class Room(TimeStampedModel):
    floor = models.ForeignKey(
        Floor,
        on_delete=models.CASCADE,
        related_name="room",
        verbose_name=_("Этаж"),
    )
    number = models.CharField(_("Номер комнаты"), max_length=20)
    room_type = models.CharField(
        _("Тип комнаты"),
        max_length=20,
        choices=RoomType.choices,
        default=RoomType.DOUBLE,
    )
    gender = models.CharField(
        _("Для кого"),
        max_length=10,
        choices=RoomGender.choices,
    )

    class Meta:
        verbose_name = _("Комната")
        verbose_name_plural = _("Комнаты")
        constraints = [
            models.UniqueConstraint(
                fields=["floor", "number"],
                name="unique_floor_number",
            )
        ]

    def __str__(self) -> str:
        return (
            f"{self.floor.building.name} - {_('Этаж')} "
            f"{self.floor.number} - {_('Комната')} {self.number}"
        )


class Bed(TimeStampedModel):
    room = models.ForeignKey(
        "Room",
        on_delete=models.CASCADE,
        related_name="beds",
        verbose_name=_("Комната"),
    )
    number = models.PositiveSmallIntegerField(_("Номер места"))
    state = models.CharField(
        _("Состояние"),
        max_length=20,
        choices=BedState.choices,
        default=BedState.NORMAL,
    )

    class Meta:
        verbose_name = _("Место")
        verbose_name_plural = _("Места")
        constraints = [
            models.UniqueConstraint(
                fields=["room", "number"],
                name="unique_room_bed",
            )
        ]

    def __str__(self) -> str:
        return f"{_('Место')} №{self.number} ({self.room})"
