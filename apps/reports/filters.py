import math

from django.contrib.gis.geos import Polygon
from django_filters import rest_framework as filters
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework.exceptions import ValidationError

from .models import Category, Report


def parse_bbox(value):
    try:
        west, south, east, north = (float(part) for part in value.split(","))
    except ValueError as error:
        raise ValidationError({"bbox": ["Use the format west,south,east,north."]}) from error
    in_range = -180 <= west < east <= 180 and -90 <= south < north <= 90
    if not in_range or not all(map(math.isfinite, (west, south, east, north))):
        raise ValidationError({"bbox": ["The bounding box is not valid."]})
    return Polygon.from_bbox((west, south, east, north))


class ReportFilter(filters.FilterSet):
    category = extend_schema_field(OpenApiTypes.STR)(
        filters.ModelMultipleChoiceFilter(
            field_name="category__code", to_field_name="code", queryset=Category.objects.all()
        )
    )
    group = filters.ChoiceFilter(field_name="category__group", choices=Category.Group.choices)
    status = filters.MultipleChoiceFilter(choices=Report.Status.choices)
    priority = filters.MultipleChoiceFilter(choices=Report.Priority.choices)
    team = filters.UUIDFilter(method="filter_team")
    overdue = filters.BooleanFilter(method="filter_overdue")
    is_open = filters.BooleanFilter(method="filter_open")
    is_duplicate = filters.BooleanFilter(
        field_name="duplicate_of", lookup_expr="isnull", exclude=True
    )
    mine = filters.BooleanFilter(method="filter_mine")
    assigned_to_me = filters.BooleanFilter(
        method="filter_assigned_to_me",
        help_text="Reports assigned to my team or to me. Combine with is_open for past ones.",
    )
    created_after = filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="gte")
    created_before = filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="lt")
    bbox = filters.CharFilter(method="filter_bbox", label="west,south,east,north")

    class Meta:
        model = Report
        fields = []

    def filter_team(self, queryset, name, value):
        return queryset.filter(assignments__team=value, assignments__ended_at__isnull=True)

    def filter_overdue(self, queryset, name, value):
        overdue = Report.objects.overdue().values("pk")
        return queryset.filter(pk__in=overdue) if value else queryset.exclude(pk__in=overdue)

    def filter_open(self, queryset, name, value):
        if value:
            return queryset.filter(status__in=Report.OPEN_STATUSES)
        return queryset.exclude(status__in=Report.OPEN_STATUSES)

    def filter_mine(self, queryset, name, value):
        user = self.request.user
        return queryset.filter(reporter=user) if value else queryset.exclude(reporter=user)

    def filter_assigned_to_me(self, queryset, name, value):
        assigned = Report.objects.assigned_to(self.request.user).values("pk")
        return queryset.filter(pk__in=assigned) if value else queryset.exclude(pk__in=assigned)

    def filter_bbox(self, queryset, name, value):
        return queryset.filter(location__bboverlaps=parse_bbox(value))
