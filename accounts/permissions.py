from rest_framework.permissions import BasePermission


class IsOrganizer(BasePermission):
    message = "Un compte organisateur validé est nécessaire."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_staff or user.is_superuser:
            return True
        profile = getattr(user, "profile", None)
        return bool(profile and profile.is_organizer)
