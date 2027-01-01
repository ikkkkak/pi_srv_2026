import random
from datetime import timedelta
from io import BytesIO

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from PIL import Image

from apps.accounts.models import User
from apps.operations.models import Team
from apps.operations.services import assign, close, reject, resolve, start, verify
from apps.reports.models import Category, Report
from apps.reports.services import create_report, refresh_priority

CENTRE = (18.0866, -15.9750)

SAMPLES = [
    ("pothole", "Large pothole in the right lane", "Tevragh Zeina"),
    ("pothole", "Several deep holes after the junction", "Ksar"),
    ("road-collapse", "The edge of the road has collapsed", "Sebkha"),
    ("flooded-road", "Standing water across both lanes", "El Mina"),
    ("sand-on-road", "Sand covers half of the road", "Toujounine"),
    ("damaged-sign", "The stop sign is on the ground", "Arafat"),
    ("broken-light", "No street lighting for three nights", "Dar Naim"),
    ("obstacle", "Concrete block left on the road", "Teyarett"),
    ("water-leak", "Water is running from a broken pipe", "Riyad"),
    ("electrical-hazard", "A cable is hanging above the pavement", "Ksar"),
    ("road-accident", "Two cars are blocking the junction", "Arafat"),
    ("fire", "Smoke is coming out of a shop", "Sebkha"),
]


class Command(BaseCommand):
    help = "Create demonstration accounts, teams and reports"

    def add_arguments(self, parser):
        parser.add_argument("--password", required=True, help="Password of the web accounts")
        parser.add_argument("--reports", type=int, default=40)

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demonstration data is only available in development.")
        if Report.objects.exists():
            raise CommandError("The database already contains reports.")

        rng = random.Random(7)
        password = options["password"]
        chief = self.create_user("+22222000001", "Demo Chief", User.Role.CHIEF, password)
        chief.is_staff = chief.is_superuser = True
        chief.save(update_fields=["is_staff", "is_superuser"])
        operator = self.create_user("+22222000002", "Demo Operator", User.Role.OPERATOR, password)
        teams = []
        for number, name in enumerate(["Team North", "Team South"]):
            agent = self.create_user(
                f"+2222200001{number}", f"Demo Agent {number + 1}", User.Role.AGENT
            )
            leader = self.create_user(
                f"+2222200002{number}", f"Demo Leader {number + 1}", User.Role.LEADER, password
            )
            team, _ = Team.objects.update_or_create(name=name, defaults={"leader": leader})
            team.members.add(agent)
            teams.append((team, agent))
        citizens = [
            self.create_user(f"+2222200010{number}", f"Demo Citizen {number + 1}")
            for number in range(6)
        ]

        categories = {category.code: category for category in Category.objects.all()}
        for _ in range(options["reports"]):
            code, description, address = rng.choice(SAMPLES)
            latitude = CENTRE[0] + rng.uniform(-0.05, 0.05)
            longitude = CENTRE[1] + rng.uniform(-0.05, 0.05)
            witnesses = rng.sample(citizens, rng.choice([1, 1, 1, 2, 3]))
            report, *_ = [
                create_report(
                    witness,
                    categories[code],
                    latitude + index * 0.00005,
                    longitude,
                    description=description,
                    address=address,
                )[0]
                for index, witness in enumerate(witnesses)
            ]
            if report.duplicate_of_id:
                continue
            created_at = timezone.now() - timedelta(hours=rng.uniform(0, 240))
            Report.objects.filter(pk=report.pk).update(created_at=created_at)
            report.refresh_from_db()
            refresh_priority(report)
            self.advance(report, rng, operator, teams)

        self.stdout.write(self.style.SUCCESS("Demonstration data created"))
        self.stdout.write(f"Chief:    {chief.phone}")
        self.stdout.write(f"Operator: {operator.phone}")
        self.stdout.write(f"Leaders:  {', '.join(team.leader.phone for team, _ in teams)}")
        self.stdout.write(f"Agents:   {', '.join(agent.phone for _, agent in teams)}")
        self.stdout.write(f"Citizens: {citizens[0].phone} to {citizens[-1].phone}")

    def create_user(self, phone, full_name, role=User.Role.CITIZEN, password=None):
        if User.objects.filter(phone=phone).exists():
            raise CommandError(f"{phone} already exists.")
        return User.objects.create_user(phone, password, full_name=full_name, role=role)

    def advance(self, report, rng, operator, teams):
        step = rng.choice(
            ["submitted", "verified", "assigned", "started", "closed", "closed", "rejected"]
        )
        if step == "submitted":
            return
        if step == "rejected":
            reject(report, operator, "The location does not match the description.")
            return
        verify(report, operator)
        if step == "verified":
            return
        team, agent = rng.choice(teams)
        assign(report, operator, team)
        if step == "assigned":
            return
        start(report, agent)
        if step == "started":
            return
        resolve(report, agent, [self.create_photo()])
        close(report, operator)
        age = timezone.now() - report.created_at
        resolved_at = report.created_at + age * rng.uniform(0.1, 0.9)
        Report.objects.filter(pk=report.pk).update(resolved_at=resolved_at)

    def create_photo(self):
        output = BytesIO()
        Image.new("RGB", (800, 600), "#7a8b6f").save(output, format="JPEG")
        return ContentFile(output.getvalue(), name="photo.jpg")
