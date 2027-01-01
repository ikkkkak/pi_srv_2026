from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.sms import MemorySMSBackend
from apps.operations.models import Team
from apps.reports.models import Category
from apps.reports.services import create_report

PASSWORD = "Nouakchott-2026-routes"


@pytest.fixture(autouse=True)
def isolated_files(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    MemorySMSBackend.outbox.clear()


@pytest.fixture
def make_user(db):
    counter = iter(range(100, 999))

    def make(role=User.Role.CITIZEN, **fields):
        password = PASSWORD if User(role=role).signs_in_with_password else None
        fields.setdefault("full_name", f"{role} user")
        return User.objects.create_user(f"+22222333{next(counter)}", password, role=role, **fields)

    return make


@pytest.fixture
def citizen(make_user):
    return make_user()


@pytest.fixture
def operator(make_user):
    return make_user(User.Role.OPERATOR)


@pytest.fixture
def chief(make_user):
    return make_user(User.Role.CHIEF)


@pytest.fixture
def agent(make_user):
    return make_user(User.Role.AGENT)


@pytest.fixture
def leader(make_user):
    return make_user(User.Role.LEADER)


@pytest.fixture
def team(agent):
    team = Team.objects.create(name="Team North")
    team.members.add(agent)
    return team


@pytest.fixture
def client_for():
    def build(user=None):
        client = APIClient()
        if user:
            client.force_authenticate(user)
        return client

    return build


@pytest.fixture
def make_photo():
    def make(image_format="JPEG", size=(80, 60), name="photo.jpg", **options):
        output = BytesIO()
        Image.new("RGB", size, "grey").save(output, format=image_format, **options)
        return SimpleUploadedFile(name, output.getvalue(), content_type="image/jpeg")

    return make


@pytest.fixture
def make_report(make_user):
    def make(reporter=None, category="pothole", latitude=18.0866, longitude=-15.9750, **fields):
        fields.setdefault("description", "Deep hole in the road")
        report, _ = create_report(
            reporter or make_user(),
            Category.objects.get(code=category),
            latitude,
            longitude,
            **fields,
        )
        return report

    return make
