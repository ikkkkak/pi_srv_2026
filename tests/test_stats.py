from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.reports.models import Report

pytestmark = pytest.mark.django_db


def test_overview(make_report, client_for, operator):
    done = make_report()
    make_report(category="fire", latitude=18.2)
    make_report(category="fire", latitude=18.2)
    Report.objects.filter(pk=done.pk).update(
        status="closed", resolved_at=done.created_at + timedelta(hours=6)
    )
    data = client_for(operator).get("/api/v1/stats/overview/").data
    assert (data["total"], data["open"], data["duplicates"]) == (2, 1, 1)
    assert data["average_resolution_hours"] == 6.0
    assert data["on_time_rate"] == 100.0
    assert data["by_status"]["closed"] == 1
    assert data["by_priority"]["critical"] == 1
    assert {item["code"]: item["open"] for item in data["by_category"]} == {
        "pothole": 0,
        "fire": 1,
    }


def test_overview_without_reports(client_for, operator):
    data = client_for(operator).get("/api/v1/stats/overview/").data
    assert data["average_resolution_hours"] is None
    assert data["on_time_rate"] is None


def test_trends_cover_every_day(make_report, client_for, operator):
    make_report()
    data = client_for(operator).get("/api/v1/stats/trends/").data
    assert len(data) == 30
    assert data[-1] == {
        "date": timezone.localdate().isoformat(),
        "created": 1,
        "resolved": 0,
    }


def test_hotspots(make_report, client_for, operator):
    for category in ("pothole", "obstacle", "fire"):
        make_report(category=category)
    make_report(latitude=18.2)
    data = client_for(operator).get("/api/v1/stats/hotspots/").data
    assert len(data) == 1
    assert data[0]["reports"] == 3
    assert data[0]["latitude"] == pytest.approx(18.0866, abs=0.005)


def test_statistics_are_private(client_for, citizen):
    for name in ("overview", "trends", "hotspots"):
        assert client_for(citizen).get(f"/api/v1/stats/{name}/").status_code == 403


def test_invalid_period_is_refused(client_for, operator):
    url = "/api/v1/stats/overview/?date_from=2026-02-01&date_to=2026-01-01"
    assert client_for(operator).get(url).status_code == 400


def test_demo_data(settings):
    settings.DEBUG = True
    call_command("seed_demo", password="Demo-password-2026", reports=30, verbosity=0)
    assert Report.objects.primary().count() >= 30
    assert Report.objects.filter(duplicate_of__isnull=False).exists()


def test_public_pages(client):
    assert client.get("/health/").json() == {"status": "ok"}
    assert client.get("/api/schema/").status_code == 200
    assert client.get("/api/docs/").status_code == 200


def test_admin_pages(client, chief, make_report):
    chief.is_staff = chief.is_superuser = True
    chief.save()
    client.force_login(chief)
    report = make_report()
    pages = [
        "accounts/user/",
        "accounts/user/add/",
        f"accounts/user/{chief.pk}/change/",
        "reports/category/",
        "reports/report/",
        f"reports/report/{report.pk}/change/",
        "operations/team/add/",
    ]
    for page in pages:
        assert client.get(f"/admin/{page}").status_code == 200
