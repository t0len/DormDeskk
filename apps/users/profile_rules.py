from django.core.exceptions import ValidationError
from django.db.models import Exists, OuterRef, QuerySet
from django.utils.translation import gettext as _

from apps.residency.constants import ResidencyStatus
from apps.residency.models import Residency
from apps.users.models import StudentProfile, User
from apps.users.services import is_commandant


def user_has_active_residency(user_id: int) -> bool:
    """Return whether the student currently lives in the dormitory"""
    return Residency.objects.filter(
        student_id=user_id,
        status=ResidencyStatus.ACTIVE,
    ).exists()


def users_with_residency_flag() -> QuerySet[User]:
    """Users with the profile joined and has_active_residency annotated"""
    active_residency = Residency.objects.filter(
        student_id=OuterRef("pk"),
        status=ResidencyStatus.ACTIVE,
    )
    return (
        User.objects.select_related("student_profile")
        .annotate(has_active_residency=Exists(active_residency))
        .order_by("email")
    )


def delete_student_profile(profile: StudentProfile) -> None:
    """Delete a profile that has no active residency"""
    if user_has_active_residency(profile.user_id):
        raise ValidationError(_("This student has an active residency"))
    profile.delete()


def change_user_role(user: User, role: str) -> None:
    if role == user.role:
        return
    has_profile = StudentProfile.objects.filter(user=user).exists()
    if has_profile and role != User.Role.STUDENT:
        raise ValidationError(_("Remove the student profile before changing the role"))


def deactivate_user(*, actor: User, target: User) -> User:
    """Mark another user's account inactive. a commandant cannot deactivate self"""
    if not is_commandant(actor):
        raise ValidationError(_("Only a commandant can deactivate a user"))
    if actor.pk == target.pk:
        raise ValidationError(_("You cannot deactivate your own account"))
    if not target.is_active:
        raise ValidationError(_("This user is already inactive"))
    target.is_active = False
    target.save(update_fields=["is_active", "updated_at"])
    return target
