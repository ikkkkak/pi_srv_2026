from apps.accounts.models import User

from .messages import render
from .models import Notification


def notify(users, kind, report):
    Notification.objects.bulk_create(
        Notification(
            recipient=user,
            report=report,
            kind=kind,
            message=render(kind, user.language, report.reference),
        )
        for user in users
        if user.is_active
    )


def notify_supervisors(kind, report, chiefs_only=False):
    roles = [User.Role.CHIEF]
    if not chiefs_only:
        roles.append(User.Role.OPERATOR)
    notify(User.objects.filter(role__in=roles, is_active=True), kind, report)
