"""Role-based permissions shared by all viewsets."""
from rest_framework.permissions import BasePermission, SAFE_METHODS

ADMIN_ROLES = ('zilla_parishad_admin', 'gram_panchayat_admin', 'department_official')


def is_admin(user):
    return bool(user and user.is_authenticated and (user.role in ADMIN_ROLES or user.is_superuser))


class IsStaffRole(BasePermission):
    """Only government staff (any admin role)."""

    def has_permission(self, request, view):
        return is_admin(request.user)


class IsStaffOrReadOnly(BasePermission):
    """Any logged-in user may read; only staff may create/update/delete."""

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        if request.method in SAFE_METHODS:
            return True
        return is_admin(request.user)


class IsStaffOrOwnerCreate(BasePermission):
    """Citizens may create/read their own records (queryset is scoped by the view);
    update/delete is staff only."""

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        if request.method in SAFE_METHODS or request.method == 'POST':
            return True
        return is_admin(request.user)


class IsZPAdmin(BasePermission):
    """District-level authority: may change system-wide settings (scheduler, feeds)."""

    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and (u.role == 'zilla_parishad_admin' or u.is_superuser))


class IsZPAdminOrStaffReadOnly(BasePermission):
    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return is_admin(request.user)
        return IsZPAdmin().has_permission(request, view)
