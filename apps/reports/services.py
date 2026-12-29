from django.contrib.gis.db.models.functions import Distance
from django.contrib.gis.geos import Point
from django.contrib.gis.measure import D
from django.db import transaction
from django.utils import timezone

from apps.common.exceptions import Conflict
from apps.notifications.models import Notification
from apps.notifications.services import notify, notify_supervisors

from .models import Category, Confirmation, Report, ReportEvent, ReportPhoto
from .priority import deadline_for, score_report


def make_point(latitude, longitude):
    return Point(longitude, latitude, srid=4326)


def lock_report(pk):
    return (
        Report.objects.select_for_update(of=("self",))
        .select_related("category", "reporter")
        .get(pk=pk)
    )


def record_event(report, event_type, actor=None, note="", is_internal=False):
    return ReportEvent.objects.create(
        report=report, type=event_type, actor=actor, note=note, is_internal=is_internal
    )


def add_photos(report, images, user, kind=ReportPhoto.Kind.BEFORE):
    for image in images:
        ReportPhoto.objects.create(report=report, image=image, uploaded_by=user, kind=kind)


def reports_near(point, radius, category=None):
    reports = Report.objects.primary().open()
    if category is not None:
        reports = reports.filter(category=category)
    return (
        reports.filter(location__dwithin=(point, D(m=radius)))
        .annotate(distance=Distance("location", point))
        .order_by("distance", "created_at")
    )


def refresh_priority(report):
    report.confirmation_count = report.confirmations.count()
    in_danger = report.people_in_danger or report.duplicates.filter(people_in_danger=True).exists()
    score = score_report(report.category.severity, in_danger, report.confirmation_count)
    became_critical = (
        score.level == Report.Priority.CRITICAL and report.priority != Report.Priority.CRITICAL
    )
    report.priority_score = score.total
    report.priority = score.level
    report.due_at = deadline_for(report.created_at, report.category.response_hours, score.level)
    report.save(
        update_fields=[
            "confirmation_count",
            "priority_score",
            "priority",
            "due_at",
            "updated_at",
        ]
    )
    if became_critical and report.duplicate_of_id is None and report.is_open:
        notify_supervisors(Notification.Kind.CRITICAL_REPORT, report)


def _attach(report, primary, actor=None):
    report.duplicate_of = primary
    report.status = primary.status
    report.save(update_fields=["duplicate_of", "status", "updated_at"])
    if report.reporter_id != primary.reporter_id:
        Confirmation.objects.get_or_create(report=primary, user=report.reporter)
    record_event(
        report,
        ReportEvent.Type.GROUPED,
        actor=actor,
        note=primary.reference,
        is_internal=actor is not None,
    )


@transaction.atomic
def create_report(reporter, category, latitude, longitude, photos=(), client_ref=None, **fields):
    Category.objects.select_for_update().get(pk=category.pk)
    if client_ref:
        existing = Report.objects.filter(reporter=reporter, client_ref=client_ref).first()
        if existing:
            return existing, False

    point = make_point(latitude, longitude)
    nearest = reports_near(point, category.duplicate_radius, category).first()
    primary = lock_report(nearest.pk) if nearest else None
    if primary and not (primary.is_open and primary.duplicate_of_id is None):
        primary = None

    report = Report.objects.create(
        reporter=reporter,
        category=category,
        location=point,
        client_ref=client_ref,
        duplicate_of=primary,
        **fields,
    )
    add_photos(report, photos, reporter)
    record_event(report, ReportEvent.Type.CREATED, actor=reporter)
    if primary:
        _attach(report, primary)
        refresh_priority(primary)
    refresh_priority(report)
    return report, True


def _lock_open_primary(pk):
    report = lock_report(pk)
    if report.duplicate_of_id:
        raise Conflict("This report is grouped with another one. Use the main report.")
    if not report.is_open:
        raise Conflict("This report is no longer open.")
    return report


@transaction.atomic
def confirm_report(report, user):
    report = _lock_open_primary(report.pk)
    if report.reporter_id == user.pk:
        raise Conflict("You cannot confirm your own report.")
    _, created = Confirmation.objects.get_or_create(report=report, user=user)
    if created:
        refresh_priority(report)
    return report


@transaction.atomic
def withdraw_confirmation(report, user):
    report = _lock_open_primary(report.pk)
    if report.duplicates.filter(reporter=user).exists():
        raise Conflict("Your own report is grouped with this one.")
    deleted, _ = Confirmation.objects.filter(report=report, user=user).delete()
    if deleted:
        refresh_priority(report)
    return report


@transaction.atomic
def merge_report(report, primary, actor):
    if report.pk == primary.pk:
        raise Conflict("A report cannot be grouped with itself.")
    locked = {pk: lock_report(pk) for pk in sorted([report.pk, primary.pk])}
    report, primary = locked[report.pk], locked[primary.pk]
    if primary.duplicate_of_id or not primary.is_open:
        raise Conflict("The target must be an open main report.")
    if report.duplicate_of_id:
        raise Conflict("This report is already grouped.")
    if report.status not in (Report.Status.SUBMITTED, Report.Status.VERIFIED):
        raise Conflict("Only submitted or verified reports can be grouped.")

    for confirmation in report.confirmations.exclude(user=primary.reporter):
        Confirmation.objects.get_or_create(report=primary, user_id=confirmation.user_id)
    report.confirmations.all().delete()
    for duplicate in report.duplicates.select_related("reporter"):
        _attach(duplicate, primary, actor)
    _attach(report, primary, actor)
    refresh_priority(report)
    refresh_priority(primary)
    return report


@transaction.atomic
def split_report(report, actor):
    primary_id = report.duplicate_of_id
    if primary_id is None:
        raise Conflict("This report is not grouped with another one.")
    primary = lock_report(primary_id)
    report = lock_report(report.pk)
    if report.duplicate_of_id != primary.pk:
        raise Conflict("This report has just been changed. Reload it and try again.")
    if not primary.is_open:
        raise Conflict("The main report is no longer open.")
    _detach(report, actor)
    if not primary.duplicates.filter(reporter=report.reporter).exists():
        primary.confirmations.filter(user=report.reporter).delete()
    refresh_priority(report)
    refresh_priority(primary)
    return report


def _detach(report, actor):
    report.duplicate_of = None
    report.status = Report.Status.SUBMITTED
    report.priority = Report.Priority.LOW
    report.save(update_fields=["duplicate_of", "status", "priority", "updated_at"])
    record_event(report, ReportEvent.Type.SEPARATED, actor=actor, is_internal=True)


def release_duplicates(report, actor):
    released = list(report.duplicates.select_related("category", "reporter").order_by("created_at"))
    if not released:
        return
    successor, *others = released
    _detach(successor, actor)
    for duplicate in others:
        duplicate.status = successor.status
        _attach(duplicate, successor, actor)
    refresh_priority(successor)


def escalate_overdue_reports():
    count = 0
    with transaction.atomic():
        overdue = (
            Report.objects.primary()
            .overdue()
            .filter(escalated_at__isnull=True)
            .select_for_update(skip_locked=True, of=("self",))
            .select_related("category")
        )
        for report in overdue:
            report.escalated_at = timezone.now()
            report.save(update_fields=["escalated_at", "updated_at"])
            record_event(report, ReportEvent.Type.ESCALATED, is_internal=True)
            notify_supervisors(Notification.Kind.OVERDUE_REPORT, report, chiefs_only=True)
            count += 1
    return count


def notify_reporters(report, kind):
    recipients = {report.reporter}
    recipients.update(
        duplicate.reporter for duplicate in report.duplicates.select_related("reporter")
    )
    notify(recipients, kind, report)
