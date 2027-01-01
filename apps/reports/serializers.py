from django.conf import settings
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework_gis.serializers import GeoFeatureModelSerializer

from apps.accounts.models import User
from apps.accounts.serializers import PersonSerializer
from apps.common.fields import LatitudeField, LongitudeField
from apps.operations.models import Team
from apps.operations.serializers import AssignmentSerializer

from .models import Category, Report, ReportEvent, ReportPhoto
from .photos import PhotoField


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = [
            "id",
            "code",
            "group",
            "name_fr",
            "name_ar",
            "name_en",
            "severity",
            "response_hours",
            "duplicate_radius",
            "emergency_phone",
            "is_active",
        ]


class CategorySummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "code", "group", "name_fr", "name_ar", "name_en"]


class PhotoSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReportPhoto
        fields = ["id", "kind", "image", "created_at"]


class EventSerializer(serializers.ModelSerializer):
    actor = serializers.SerializerMethodField()

    class Meta:
        model = ReportEvent
        fields = ["id", "type", "note", "actor", "created_at"]

    def get_actor(self, event) -> str | None:
        user = self.context["request"].user
        if event.actor is None or not user.supervises:
            return None
        return str(event.actor)


class ReportSerializer(serializers.ModelSerializer):
    category = CategorySummarySerializer(read_only=True)
    latitude = serializers.FloatField(source="location.y", read_only=True)
    longitude = serializers.FloatField(source="location.x", read_only=True)
    cover = serializers.SerializerMethodField()

    class Meta:
        model = Report
        fields = [
            "id",
            "reference",
            "category",
            "description",
            "latitude",
            "longitude",
            "address",
            "people_in_danger",
            "status",
            "priority",
            "priority_score",
            "confirmation_count",
            "duplicate_of",
            "is_overdue",
            "due_at",
            "escalated_at",
            "resolved_at",
            "closed_at",
            "cover",
            "created_at",
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_cover(self, report):
        photo = next(iter(report.photos.all()), None)
        return self.context["request"].build_absolute_uri(photo.image.url) if photo else None


class ReportDetailSerializer(ReportSerializer):
    reporter = serializers.SerializerMethodField()
    photos = serializers.SerializerMethodField()
    timeline = serializers.SerializerMethodField()
    assignment = serializers.SerializerMethodField()

    class Meta(ReportSerializer.Meta):
        fields = [*ReportSerializer.Meta.fields, "reporter", "photos", "timeline", "assignment"]
        read_only_fields = fields

    @extend_schema_field(PersonSerializer(allow_null=True))
    def get_reporter(self, report):
        user = self.context["request"].user
        if user.supervises or report.reporter_id == user.pk:
            return PersonSerializer(report.reporter).data
        return None

    @extend_schema_field(PhotoSerializer(many=True))
    def get_photos(self, report):
        photos = list(report.photos.all())
        if report.duplicate_of:
            photos += [
                photo
                for photo in report.duplicate_of.photos.all()
                if photo.kind == ReportPhoto.Kind.AFTER
            ]
        return PhotoSerializer(photos, many=True, context=self.context).data

    @extend_schema_field(EventSerializer(many=True))
    def get_timeline(self, report):
        user = self.context["request"].user
        events = list(report.events.all())
        if report.duplicate_of:
            own_steps = {
                ReportEvent.Type.CREATED,
                ReportEvent.Type.GROUPED,
                ReportEvent.Type.SEPARATED,
            }
            events += [
                event for event in report.duplicate_of.events.all() if event.type not in own_steps
            ]
            events.sort(key=lambda event: event.created_at)
        if user.role == user.Role.CITIZEN:
            events = [event for event in events if not event.is_internal]
        return EventSerializer(events, many=True, context=self.context).data

    @extend_schema_field(AssignmentSerializer(allow_null=True))
    def get_assignment(self, report):
        if self.context["request"].user.role == "citizen":
            return None
        source = report.duplicate_of or report
        active = next((item for item in source.assignments.all() if not item.ended_at), None)
        return AssignmentSerializer(active).data if active else None


class ReportCreateSerializer(serializers.Serializer):
    category = serializers.SlugRelatedField(
        slug_field="code", queryset=Category.objects.filter(is_active=True)
    )
    description = serializers.CharField(max_length=2000)
    latitude = LatitudeField()
    longitude = LongitudeField()
    address = serializers.CharField(max_length=255, required=False, allow_blank=True)
    people_in_danger = serializers.BooleanField(default=False)
    photos = serializers.ListField(
        child=PhotoField(),
        required=False,
        max_length=settings.REPORT_MAX_PHOTOS,
        help_text="Required unless the category is an emergency.",
    )
    client_ref = serializers.UUIDField(
        required=False,
        help_text="Identifier generated by the app so a retried upload is saved only once.",
    )

    def validate(self, attrs):
        is_emergency = attrs["category"].group == Category.Group.EMERGENCY
        if not is_emergency and not attrs.get("photos"):
            raise serializers.ValidationError({"photos": ["Add at least one photo."]})
        return attrs


class NearbyQuerySerializer(serializers.Serializer):
    latitude = LatitudeField()
    longitude = LongitudeField()
    radius = serializers.IntegerField(min_value=10, max_value=5000, default=500)
    category = serializers.SlugRelatedField(
        slug_field="code", queryset=Category.objects.all(), required=False
    )


class NearbyReportSerializer(serializers.ModelSerializer):
    category = CategorySummarySerializer(read_only=True)
    latitude = serializers.FloatField(source="location.y", read_only=True)
    longitude = serializers.FloatField(source="location.x", read_only=True)
    distance = serializers.SerializerMethodField(help_text="Distance in metres")
    description = serializers.SerializerMethodField(
        help_text="Empty until an operator has verified the report."
    )
    cover = serializers.SerializerMethodField(
        help_text="Empty until an operator has verified the report."
    )
    is_mine = serializers.SerializerMethodField()
    is_confirmed_by_me = serializers.BooleanField(read_only=True)

    class Meta:
        model = Report
        fields = [
            "id",
            "category",
            "description",
            "latitude",
            "longitude",
            "distance",
            "status",
            "confirmation_count",
            "cover",
            "is_mine",
            "is_confirmed_by_me",
            "created_at",
        ]

    def get_distance(self, report) -> int:
        return round(report.distance.m)

    def get_description(self, report) -> str:
        return "" if report.status == Report.Status.SUBMITTED else report.description

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_cover(self, report):
        if report.status == Report.Status.SUBMITTED:
            return None
        photo = next(iter(report.photos.all()), None)
        return self.context["request"].build_absolute_uri(photo.image.url) if photo else None

    def get_is_mine(self, report) -> bool:
        return report.reporter_id == self.context["request"].user.pk


class ReportFeatureSerializer(GeoFeatureModelSerializer):
    category = serializers.CharField(source="category.code", read_only=True)

    class Meta:
        model = Report
        geo_field = "location"
        fields = [
            "id",
            "reference",
            "category",
            "status",
            "priority",
            "priority_score",
            "is_overdue",
            "confirmation_count",
            "created_at",
        ]


class ConfirmationResultSerializer(serializers.ModelSerializer):
    class Meta:
        model = Report
        fields = ["id", "confirmation_count", "priority"]
        read_only_fields = fields


class NoteSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=1000)


class AssignSerializer(serializers.Serializer):
    team = serializers.PrimaryKeyRelatedField(
        queryset=Team.objects.filter(is_active=True), required=False
    )
    leader = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(role=User.Role.LEADER, is_active=True),
        required=False,
        help_text="Assigns the report to this team leader personally, instead of a whole team.",
    )
    instructions = serializers.CharField(
        max_length=1000, required=False, allow_blank=True, default=""
    )

    def validate_team(self, team):
        has_leader = team.leader is not None and team.leader.is_active
        if not has_leader and not team.members.filter(is_active=True, role="agent").exists():
            raise serializers.ValidationError("This team has no active members.")
        return team

    def validate_leader(self, leader):
        if not Team.objects.filter(leader=leader, is_active=True).exists():
            raise serializers.ValidationError("This person does not lead an active team.")
        return leader

    def validate(self, attrs):
        if ("team" in attrs) == ("leader" in attrs):
            raise serializers.ValidationError("Choose either a team or a team leader.")
        leader = attrs.pop("leader", None)
        if leader:
            attrs["team"] = leader.led_team
            attrs["assignee"] = leader
        return attrs


class ResolveSerializer(NoteSerializer):
    photos = serializers.ListField(
        child=PhotoField(),
        min_length=1,
        max_length=settings.REPORT_MAX_PHOTOS,
        help_text="Photos taken after the work.",
    )


class MergeSerializer(serializers.Serializer):
    primary = serializers.PrimaryKeyRelatedField(queryset=Report.objects.all())
