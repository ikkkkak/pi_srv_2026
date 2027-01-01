from rest_framework.permissions import BasePermission

from apps.accounts.models import User


class HasRole(BasePermission):
    roles = ()

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.role in self.roles)


class IsChief(HasRole):
    roles = (User.Role.CHIEF,)


class IsOperatorOrChief(HasRole):
    roles = (User.Role.OPERATOR, User.Role.CHIEF)


class IsFieldStaff(HasRole):
    roles = (User.Role.AGENT, User.Role.LEADER)
