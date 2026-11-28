from rest_framework.permissions import BasePermission


class IsAuthenticatedActiveUser(BasePermission):
    """Require an authenticated, active account for protected API views."""

    message = "Authentication is required."
    code = "authentication_required"

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_active)
