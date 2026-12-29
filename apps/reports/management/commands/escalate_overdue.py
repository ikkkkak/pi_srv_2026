from django.core.management.base import BaseCommand

from apps.reports.services import escalate_overdue_reports


class Command(BaseCommand):
    help = "Escalate open reports that have passed their deadline"

    def handle(self, *args, **options):
        count = escalate_overdue_reports()
        self.stdout.write(self.style.SUCCESS(f"{count} report(s) escalated"))
