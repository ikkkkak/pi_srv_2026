from datetime import datetime, time, timedelta

from django.contrib.gis.db.models import GeometryField
from django.contrib.gis.db.models.functions import SnapToGrid
from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import Cast, TruncDate
from django.utils import timezone

from apps.reports.models import Report

METRES_PER_DEGREE = 111_320
DEFAULT_TREND_DAYS = 30
MAX_TREND_DAYS = 366
HOTSPOT_LIMIT = 200


def _start_of(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def _within(field, date_from=None, date_to=None):
    condition = Q()
    if date_from:
        condition &= Q(**{f"{field}__gte": _start_of(date_from)})
    if date_to:
        condition &= Q(**{f"{field}__lt": _start_of(date_to + timedelta(days=1))})
    return condition


def _count_by(reports, field, choices):
    counts = dict(reports.order_by().values_list(field).annotate(Count("pk")))
    return {value: counts.get(value, 0) for value in choices.values}


def overview(date_from=None, date_to=None):
    everything = Report.objects.filter(_within("created_at", date_from, date_to))
    reports = everything.primary()
    is_open = Q(status__in=Report.OPEN_STATUSES)
    is_resolved = Q(resolved_at__isnull=False)
    totals = reports.aggregate(
        total=Count("pk"),
        open=Count("pk", filter=is_open),
        overdue=Count("pk", filter=is_open & Q(due_at__lt=timezone.now())),
        escalated=Count("pk", filter=Q(escalated_at__isnull=False)),
        confirmations=Sum("confirmation_count", default=0),
        resolved=Count("pk", filter=is_resolved),
        on_time=Count("pk", filter=is_resolved & Q(resolved_at__lte=F("due_at"))),
        duration=Avg(
            ExpressionWrapper(F("resolved_at") - F("created_at"), output_field=DurationField()),
            filter=is_resolved,
        ),
    )
    resolved, on_time = totals.pop("resolved"), totals.pop("on_time")
    duration = totals.pop("duration")
    by_category = (
        reports.order_by()
        .values(
            code=F("category__code"),
            name_fr=F("category__name_fr"),
            name_ar=F("category__name_ar"),
            name_en=F("category__name_en"),
        )
        .annotate(total=Count("pk"), open=Count("pk", filter=is_open))
        .order_by("-total", "code")
    )
    return {
        **totals,
        "duplicates": everything.filter(duplicate_of__isnull=False).count(),
        "average_resolution_hours": (
            round(duration.total_seconds() / 3600, 1) if duration is not None else None
        ),
        "on_time_rate": round(100 * on_time / resolved, 1) if resolved else None,
        "by_status": _count_by(reports, "status", Report.Status),
        "by_priority": _count_by(reports, "priority", Report.Priority),
        "by_category": by_category,
    }


def _daily_counts(field, date_from, date_to):
    return dict(
        Report.objects.primary()
        .filter(_within(field, date_from, date_to))
        .order_by()
        .annotate(day=TruncDate(field))
        .values_list("day")
        .annotate(Count("pk"))
    )


def trends(date_from=None, date_to=None):
    date_to = date_to or timezone.localdate()
    date_from = date_from or date_to - timedelta(days=DEFAULT_TREND_DAYS - 1)
    date_from = max(date_from, date_to - timedelta(days=MAX_TREND_DAYS - 1))
    created = _daily_counts("created_at", date_from, date_to)
    resolved = _daily_counts("resolved_at", date_from, date_to)
    days = (date_to - date_from).days + 1
    return [
        {"date": day, "created": created.get(day, 0), "resolved": resolved.get(day, 0)}
        for day in (date_from + timedelta(days=offset) for offset in range(days))
    ]


def hotspots(cell, minimum, category=None, date_from=None, date_to=None):
    reports = Report.objects.filter(_within("created_at", date_from, date_to)).exclude(
        status=Report.Status.REJECTED
    )
    if category:
        reports = reports.filter(category=category)
    cells = (
        reports.annotate(position=Cast("location", GeometryField(srid=4326)))
        .annotate(cell=SnapToGrid("position", cell / METRES_PER_DEGREE))
        .order_by()
        .values("cell")
        .annotate(reports=Count("pk"), average_priority=Avg("priority_score"))
        .filter(reports__gte=minimum)
        .order_by("-reports")[:HOTSPOT_LIMIT]
    )
    return [
        {
            "latitude": round(item["cell"].y, 6),
            "longitude": round(item["cell"].x, 6),
            "reports": item["reports"],
            "average_priority": round(item["average_priority"], 1),
        }
        for item in cells
    ]
