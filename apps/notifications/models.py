from django.conf import settings
from django.db import models

from apps.common.models import BaseModel


class Notification(BaseModel):
    class Kind(models.TextChoices):
        REPORT_VERIFIED = "report_verified", "Report verified"
        REPORT_REJECTED = "report_rejected", "Report rejected"
        REPORT_ASSIGNED = "report_assigned", "Report assigned"
        REPORT_STARTED = "report_started", "Work started"
        REPORT_RESOLVED = "report_resolved", "Report resolved"
        TEAM_ASSIGNMENT = "team_assignment", "New assignment for the team"
        WORK_RETURNED = "work_returned", "Work returned to the team"
        PROOF_SUBMITTED = "proof_submitted", "Proof submitted"
        CRITICAL_REPORT = "critical_report", "Critical report"
        OVERDUE_REPORT = "overdue_report", "Overdue report"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    report = models.ForeignKey(
        "reports.Report", on_delete=models.CASCADE, related_name="notifications"
    )
    kind = models.CharField(max_length=20, choices=Kind)
    message = models.CharField(max_length=255)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["recipient", "read_at"])]

    def __str__(self):
        return self.message
