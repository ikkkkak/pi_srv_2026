from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.common.models import BaseModel


class Team(BaseModel):
    name = models.CharField(max_length=80, unique=True)
    members = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name="teams",
        blank=True,
        limit_choices_to={"role": "agent"},
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Assignment(BaseModel):
    report = models.ForeignKey(
        "reports.Report", on_delete=models.CASCADE, related_name="assignments"
    )
    team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="assignments")
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    instructions = models.TextField(blank=True, max_length=1000)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["report"],
                condition=Q(ended_at__isnull=True),
                name="one_active_assignment_per_report",
            )
        ]

    def __str__(self):
        return f"{self.report} - {self.team}"
