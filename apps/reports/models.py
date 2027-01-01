import uuid

from django.conf import settings
from django.contrib.gis.db import models
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db.models import F, Q
from django.utils import timezone
from django.utils.crypto import get_random_string

from apps.common.models import BaseModel


def generate_reference():
    return "BLG-" + get_random_string(8, "23456789ABCDEFGHJKLMNPQRSTUVWXYZ")


def photo_path(photo, filename):
    return f"reports/{photo.report_id}/{uuid.uuid4()}.jpg"


class Category(BaseModel):
    class Group(models.TextChoices):
        ROAD = "road", "Road damage"
        INCIDENT = "incident", "Incident"
        EMERGENCY = "emergency", "Emergency"

    code = models.SlugField(unique=True)
    group = models.CharField(max_length=10, choices=Group)
    name_fr = models.CharField(max_length=80)
    name_ar = models.CharField(max_length=80)
    name_en = models.CharField(max_length=80)
    severity = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    response_hours = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    duplicate_radius = models.PositiveIntegerField(
        default=50, validators=[MaxValueValidator(1000)], help_text="Distance in metres"
    )
    emergency_phone = models.CharField(max_length=20, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["group", "name_en"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name_en


class ReportQuerySet(models.QuerySet):
    def open(self):
        return self.filter(status__in=Report.OPEN_STATUSES)

    def primary(self):
        return self.filter(duplicate_of__isnull=True)

    def overdue(self):
        return self.open().filter(due_at__lt=timezone.now())

    def visible_to(self, user):
        if user.supervises:
            return self
        own = Q(reporter=user)
        if user.role in (user.Role.AGENT, user.Role.LEADER):
            return self.filter(own | Q(pk__in=self._assigned_ids(user)))
        return self.filter(own)

    def assigned_to(self, user):
        return self.filter(pk__in=self._assigned_ids(user))

    def _assigned_ids(self, user):
        from apps.operations.models import Assignment

        return Assignment.objects.active_for(user).values("report")


class Report(BaseModel):
    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        VERIFIED = "verified", "Verified"
        ASSIGNED = "assigned", "Assigned"
        IN_PROGRESS = "in_progress", "In progress"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"
        REJECTED = "rejected", "Rejected"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"
        CRITICAL = "critical", "Critical"

    OPEN_STATUSES = (
        Status.SUBMITTED,
        Status.VERIFIED,
        Status.ASSIGNED,
        Status.IN_PROGRESS,
    )

    reference = models.CharField(
        max_length=12, unique=True, default=generate_reference, editable=False
    )
    client_ref = models.UUIDField(null=True, blank=True, editable=False)
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reports"
    )
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="reports")
    description = models.TextField(max_length=2000)
    location = models.PointField(geography=True, srid=4326)
    address = models.CharField(max_length=255, blank=True)
    people_in_danger = models.BooleanField(default=False)

    status = models.CharField(
        max_length=12, choices=Status, default=Status.SUBMITTED, db_index=True
    )
    duplicate_of = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="duplicates"
    )
    confirmation_count = models.PositiveIntegerField(default=0)

    priority_score = models.PositiveSmallIntegerField(default=0, db_index=True)
    priority = models.CharField(
        max_length=10, choices=Priority, default=Priority.LOW, db_index=True
    )
    due_at = models.DateTimeField(null=True, blank=True)
    escalated_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    objects = ReportQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "due_at"]),
            models.Index(fields=["-created_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["reporter", "client_ref"], name="unique_client_ref_per_reporter"
            ),
            models.CheckConstraint(
                condition=Q(duplicate_of__isnull=True) | ~Q(duplicate_of=F("id")),
                name="report_not_duplicate_of_itself",
            ),
        ]

    def __str__(self):
        return self.reference

    @property
    def is_open(self):
        return self.status in self.OPEN_STATUSES

    @property
    def is_overdue(self) -> bool:
        return bool(self.is_open and self.due_at and self.due_at < timezone.now())


class ReportPhoto(BaseModel):
    class Kind(models.TextChoices):
        BEFORE = "before", "Before"
        AFTER = "after", "After"

    report = models.ForeignKey(Report, on_delete=models.CASCADE, related_name="photos")
    kind = models.CharField(max_length=6, choices=Kind, default=Kind.BEFORE)
    image = models.ImageField(upload_to=photo_path)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.report} ({self.kind})"


class Confirmation(BaseModel):
    report = models.ForeignKey(Report, on_delete=models.CASCADE, related_name="confirmations")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="confirmations"
    )

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(fields=["report", "user"], name="unique_confirmation_per_user")
        ]

    def __str__(self):
        return f"{self.user} - {self.report}"


class ReportEvent(BaseModel):
    class Type(models.TextChoices):
        CREATED = "created", "Created"
        VERIFIED = "verified", "Verified"
        REJECTED = "rejected", "Rejected"
        ASSIGNED = "assigned", "Assigned"
        STARTED = "started", "Started"
        RESOLVED = "resolved", "Resolved"
        RETURNED = "returned", "Returned to the team"
        CLOSED = "closed", "Closed"
        ESCALATED = "escalated", "Escalated"
        GROUPED = "grouped", "Grouped with another report"
        SEPARATED = "separated", "Separated from another report"

    report = models.ForeignKey(Report, on_delete=models.CASCADE, related_name="events")
    type = models.CharField(max_length=10, choices=Type)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    note = models.TextField(blank=True, max_length=1000)
    is_internal = models.BooleanField(default=False)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.report} - {self.type}"
