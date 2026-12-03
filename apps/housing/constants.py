
from django.db import models
from django.utils.translation import gettext_lazy as _


class RoomType(models.TextChoices):
    DOUBLE = "double", _("Двухместная")
    TRIPLE = "triple", _("Трёхместная")
    QUAD = "quad", _("Четырёхместная")


class BedState(models.TextChoices):
    NORMAL = "normal", _("В порядке")
    OUT_OF_SERVICE = "out_of_service", _("Снято с эксплуатации")


class RoomGender(models.TextChoices):
    MALE = "male", _("Мужская")
    FEMALE = "female", _("Женская")
