import logging

from celery import shared_task
from redis.exceptions import RedisError

from django.core.cache import cache
from django.core.mail import send_mail
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.housing.constants import BedState
from apps.housing.models import Bed
from apps.residency.constants import ResidencyStatus
from apps.residency.models import Residency


@shared_task
def notify_commandant_bed_out_of_service(bed_id) -> dict[str, object]:
    try:
        bed = Bed.objects.select_related("room__floor__building__commandant").get(
            pk=bed_id
        )

    except Bed.DoesNotExist:
        return {"success": False, "message": "Bed not found"}

    active_residency = bed.residencies.filter(status=ResidencyStatus.ACTIVE).first()

    if not active_residency:
        return {"success": False, "message": "Not active Residency"}

    commandant = bed.room.floor.building.commandant

    if not commandant or not commandant.email:
        return {"success": False, "message": "Commandant email not found"}

    send_mail(
        subject="DormDesk: Bed taken out of service",
        message=(
            f"Hello, {commandant.first_name}!\n\n"
            f"Bed #{bed.number} in room #{bed.room.number} "
            f"of building {bed.room.floor.building.name} "
            "has been taken out of service.\n"
            "However, an active residency is still assigned to this bed."
        ),
        from_email=None,
        recipient_list=[commandant.email],
        fail_silently=False,
    )
    return {"success": True, "message": "Commandant notified"}


@shared_task
def alert_out_of_service_beds_still_occupied() -> dict[str, object]:
    beds = (
        Bed.objects.filter(
            state=BedState.OUT_OF_SERVICE, residencies__status=ResidencyStatus.ACTIVE
        )
        .select_related("room__floor__building__commandant")
        .distinct()
    )

    notified = 0

    for bed in beds:
        building = bed.room.floor.building
        commandant = building.commandant

        if not commandant or not commandant.email:
            continue

        send_mail(
            subject="DormDesk: Occupied bed out of service",
            message=(
                f"Hello, {commandant.first_name}!\n\n"
                f"Bed #{bed.number} in room {bed.room.number} "
                f"of building {building.name} is still occupied, "
                "although it has been taken out of service.\n"
                "Plese resolve this situation."
            ),
            from_email=None,
            recipient_list=[commandant.email],
            fail_silently=False,
        )

        notified += 1

    return {"success": True, "notified": notified}



@shared_task
def rebuild_building_occupancy(building_id) -> dict[str, object]:
    logger = logging.getLogger(__name__)
    today = timezone.localdate()

    active_residencies = Residency.objects.filter(
        bed_id=OuterRef("pk"),
        status=ResidencyStatus.ACTIVE,
        start_date__lte=today,
    ).filter(
        Q(
            actual_end_date__isnull=True,
            planned_end_date__gte=today,
        )
        | Q(actual_end_date__gte=today)
    )

    free_beds = (
        Bed.objects.filter(
            room__floor__building_id=building_id,
            state=BedState.NORMAL,
        )
        .annotate(has_active_residency=Exists(active_residencies))
        .filter(has_active_residency=False)
        .count()
    )

    cache_key = f"housing:building:{building_id}:free_beds"

    try:
        cache.set(cache_key, free_beds, timeout=None)
    except RedisError:
        logger.exception(
            "Failed to update occupancy cache for building %s",
            building_id,
        )
        raise

    return {
        "success": True,
        "building_id": building_id,
        "free_beds": free_beds,
    }
