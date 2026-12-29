from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.common.exceptions import Conflict
from apps.notifications.models import Notification
from apps.notifications.services import notify, notify_supervisors
from apps.reports.models import Report, ReportEvent, ReportPhoto
from apps.reports.services import (
    add_photos,
    lock_report,
    notify_reporters,
    record_event,
    release_duplicates,
)

from .models import Assignment

Status = Report.Status
Event = ReportEvent.Type
Kind = Notification.Kind

TRANSITIONS = {
    Event.VERIFIED: ({Status.SUBMITTED}, Status.VERIFIED),
    Event.REJECTED: ({Status.SUBMITTED, Status.VERIFIED}, Status.REJECTED),
    Event.ASSIGNED: (
        {Status.SUBMITTED, Status.VERIFIED, Status.ASSIGNED, Status.IN_PROGRESS},
        Status.ASSIGNED,
    ),
    Event.STARTED: ({Status.ASSIGNED}, Status.IN_PROGRESS),
    Event.RESOLVED: ({Status.IN_PROGRESS}, Status.RESOLVED),
    Event.RETURNED: ({Status.RESOLVED}, Status.IN_PROGRESS),
    Event.CLOSED: ({Status.RESOLVED}, Status.CLOSED),
}


def _lock_for(report, event):
    report = lock_report(report.pk)
    if report.duplicate_of_id:
        raise Conflict("This report is grouped with another one. Use the main report.")
    allowed, _ = TRANSITIONS[event]
    if report.status not in allowed:
        raise Conflict(f"This action is not possible while the report is {report.status}.")
    return report


def _apply(report, event, actor, note="", is_internal=False, **changes):
    report.status = TRANSITIONS[event][1]
    for field, value in changes.items():
        setattr(report, field, value)
    report.save(update_fields=["status", "updated_at", *changes])
    record_event(report, event, actor=actor, note=note, is_internal=is_internal)
    if event != Event.REJECTED:
        report.duplicates.update(status=report.status, updated_at=timezone.now(), **changes)
    return report


def _active_team(report):
    assignment = (
        Assignment.objects.filter(report=report, ended_at__isnull=True)
        .select_related("team")
        .first()
    )
    return assignment.team if assignment else None


def _require_team_member(report, user):
    team = _active_team(report)
    if team is None or not team.members.filter(pk=user.pk).exists():
        raise PermissionDenied("This report is assigned to another team.")


@transaction.atomic
def verify(report, actor, note=""):
    report = _lock_for(report, Event.VERIFIED)
    _apply(report, Event.VERIFIED, actor, note)
    notify_reporters(report, Kind.REPORT_VERIFIED)
    return report


@transaction.atomic
def reject(report, actor, reason):
    report = _lock_for(report, Event.REJECTED)
    release_duplicates(report, actor)
    _apply(report, Event.REJECTED, actor, reason)
    notify([report.reporter], Kind.REPORT_REJECTED, report)
    return report


@transaction.atomic
def assign(report, actor, team, instructions=""):
    report = _lock_for(report, Event.ASSIGNED)
    first_assignment = not Assignment.objects.filter(report=report).exists()
    Assignment.objects.filter(report=report, ended_at__isnull=True).update(ended_at=timezone.now())
    Assignment.objects.create(
        report=report, team=team, assigned_by=actor, instructions=instructions
    )
    _apply(report, Event.ASSIGNED, actor, team.name)
    notify(team.members.all(), Kind.TEAM_ASSIGNMENT, report)
    if first_assignment:
        notify_reporters(report, Kind.REPORT_ASSIGNED)
    return report


@transaction.atomic
def start(report, actor):
    report = _lock_for(report, Event.STARTED)
    _require_team_member(report, actor)
    _apply(report, Event.STARTED, actor)
    notify_reporters(report, Kind.REPORT_STARTED)
    return report


@transaction.atomic
def resolve(report, actor, photos, note=""):
    report = _lock_for(report, Event.RESOLVED)
    _require_team_member(report, actor)
    add_photos(report, photos, actor, kind=ReportPhoto.Kind.AFTER)
    _apply(report, Event.RESOLVED, actor, note, resolved_at=timezone.now())
    notify_supervisors(Kind.PROOF_SUBMITTED, report)
    return report


@transaction.atomic
def send_back(report, actor, reason):
    report = _lock_for(report, Event.RETURNED)
    _apply(report, Event.RETURNED, actor, reason, is_internal=True, resolved_at=None)
    team = _active_team(report)
    if team:
        notify(team.members.all(), Kind.WORK_RETURNED, report)
    return report


@transaction.atomic
def close(report, actor, note=""):
    report = _lock_for(report, Event.CLOSED)
    _apply(report, Event.CLOSED, actor, note, closed_at=timezone.now())
    notify_reporters(report, Kind.REPORT_RESOLVED)
    return report
