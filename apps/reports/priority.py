from dataclasses import dataclass
from datetime import timedelta

from .models import Report

SEVERITY_WEIGHT = 14
DANGER_POINTS = 15
POINTS_PER_CONFIRMATION = 3
MAX_CONFIRMATION_POINTS = 15

LEVELS = (
    (70, Report.Priority.CRITICAL),
    (50, Report.Priority.HIGH),
    (30, Report.Priority.MEDIUM),
    (0, Report.Priority.LOW),
)

DEADLINE_FACTORS = {
    Report.Priority.LOW: 1,
    Report.Priority.MEDIUM: 1,
    Report.Priority.HIGH: 0.75,
    Report.Priority.CRITICAL: 0.5,
}


@dataclass(frozen=True)
class PriorityScore:
    severity: int
    danger: int
    confirmations: int

    @property
    def total(self):
        return self.severity + self.danger + self.confirmations

    @property
    def level(self):
        return next(level for minimum, level in LEVELS if self.total >= minimum)


def score_report(severity, people_in_danger, confirmation_count):
    return PriorityScore(
        severity=severity * SEVERITY_WEIGHT,
        danger=DANGER_POINTS if people_in_danger else 0,
        confirmations=min(confirmation_count * POINTS_PER_CONFIRMATION, MAX_CONFIRMATION_POINTS),
    )


def deadline_for(created_at, response_hours, level):
    return created_at + timedelta(hours=response_hours * DEADLINE_FACTORS[level])
