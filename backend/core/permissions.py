from django.core.exceptions import ObjectDoesNotExist
from rest_framework.permissions import BasePermission

from backend.apps.core.models import Profile

ROLE_RANKS = {
    Profile.ROLE_VIEWER: 1,
    Profile.ROLE_RESCUE_COORDINATOR: 2,
    Profile.ROLE_ADMIN: 3,
}


def get_user_role(user):
    if not user or not user.is_authenticated:
        return None
    if user.is_superuser:
        return Profile.ROLE_ADMIN
    try:
        return user.profile.role
    except ObjectDoesNotExist:
        return None


def has_minimum_role(user, minimum_role):
    role = get_user_role(user)
    if role is None:
        return False
    return ROLE_RANKS.get(role, 0) >= ROLE_RANKS[minimum_role]


class IsAdmin(BasePermission):
    message = "Admin access is required."

    def has_permission(self, request, view):
        return has_minimum_role(request.user, Profile.ROLE_ADMIN)


class IsRescueCoordinator(BasePermission):
    message = "Rescue coordinator access is required."

    def has_permission(self, request, view):
        return has_minimum_role(request.user, Profile.ROLE_RESCUE_COORDINATOR)


class IsViewerOrAbove(BasePermission):
    message = "Authenticated dashboard access is required."

    def has_permission(self, request, view):
        return has_minimum_role(request.user, Profile.ROLE_VIEWER)
