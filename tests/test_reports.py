import uuid
from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image

from apps.notifications.models import Notification
from apps.reports.models import Report, ReportPhoto
from apps.reports.services import escalate_overdue_reports

pytestmark = pytest.mark.django_db

URL = "/api/v1/reports/"


def payload(**changes):
    return {
        "category": "pothole",
        "description": "Deep hole in the road",
        "latitude": 18.0866,
        "longitude": -15.975,
        **changes,
    }


def test_submit_a_report_with_photos(client_for, citizen, make_photo):
    data = payload(photos=[make_photo(), make_photo("PNG")])
    response = client_for(citizen).post(URL, data)
    assert response.status_code == 201
    assert response.data["status"] == "submitted"
    assert response.data["latitude"] == pytest.approx(18.0866)
    assert response.data["longitude"] == pytest.approx(-15.975)
    assert len(response.data["photos"]) == 2
    assert [event["type"] for event in response.data["timeline"]] == ["created"]


def test_signed_out_users_cannot_report(client_for):
    assert client_for().post(URL, payload()).status_code == 401


def test_photo_is_required_except_for_emergencies(client_for, citizen):
    client = client_for(citizen)
    assert "photos" in client.post(URL, payload()).data
    assert client.post(URL, payload(category="fire"), format="json").status_code == 201


@pytest.mark.parametrize("latitude", [91, "nan", "inf", "north"])
def test_invalid_coordinates_are_refused(client_for, citizen, make_photo, latitude):
    data = payload(latitude=latitude, photos=[make_photo()])
    assert "latitude" in client_for(citizen).post(URL, data).data


def test_files_that_are_not_photos_are_refused(client_for, citizen, make_photo):
    client = client_for(citizen)
    fake = SimpleUploadedFile("photo.jpg", b"<script></script>", content_type="image/jpeg")
    assert client.post(URL, payload(photos=[fake])).status_code == 400
    gif = make_photo("GIF", name="photo.gif")
    assert client.post(URL, payload(photos=[gif])).status_code == 400


def test_photo_metadata_is_removed_and_size_reduced(client_for, citizen, make_photo):
    exif = Image.Exif()
    exif[271] = "Phone maker"
    photo = make_photo(size=(4000, 3000), exif=exif)
    client_for(citizen).post(URL, payload(photos=[photo]))
    with Image.open(ReportPhoto.objects.get().image) as saved:
        assert not saved.getexif()
        assert max(saved.size) == 1920


def test_retried_upload_is_saved_once(client_for, citizen, make_photo):
    client = client_for(citizen)
    client_ref = str(uuid.uuid4())
    first = client.post(URL, payload(client_ref=client_ref, photos=[make_photo()]))
    second = client.post(URL, payload(client_ref=client_ref, photos=[make_photo()]))
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.data["id"] == second.data["id"]
    assert Report.objects.count() == 1


def test_nearby_report_is_grouped(make_report):
    primary = make_report()
    duplicate = make_report(latitude=18.0867)
    primary.refresh_from_db()
    assert duplicate.duplicate_of == primary
    assert primary.confirmation_count == 1


def test_distant_or_different_reports_are_not_grouped(make_report):
    make_report()
    assert make_report(latitude=18.0876).duplicate_of is None
    assert make_report(category="water-leak").duplicate_of is None


def test_closed_reports_do_not_absorb_new_ones(make_report):
    old = make_report()
    Report.objects.filter(pk=old.pk).update(status="closed")
    assert make_report().duplicate_of is None


def test_priority_rises_with_danger_and_confirmations(make_report, client_for, make_user):
    report = make_report(category="road-collapse")
    assert (report.priority_score, report.priority) == (56, "high")
    url = f"{URL}{report.pk}/confirm/"
    for _ in range(5):
        client_for(make_user()).post(url)
    report.refresh_from_db()
    assert (report.priority_score, report.priority) == (71, "critical")
    assert report.due_at == report.created_at + timedelta(hours=12)
    assert make_report(category="obstacle", people_in_danger=True).priority_score == 57


def test_danger_in_a_duplicate_raises_the_main_report(make_report):
    primary = make_report()
    make_report(people_in_danger=True)
    primary.refresh_from_db()
    assert primary.priority_score == 46


def test_confirmation_counts_once_per_user(make_report, client_for, citizen):
    report = make_report()
    url = f"{URL}{report.pk}/confirm/"
    client = client_for(citizen)
    client.post(url)
    assert client.post(url).data["confirmation_count"] == 1
    assert client.delete(url).data["confirmation_count"] == 0
    assert client_for(report.reporter).post(url).status_code == 409


def test_nearby_hides_unverified_content(make_report, client_for, citizen):
    report = make_report()
    params = {"latitude": 18.0866, "longitude": -15.9752}
    client = client_for(citizen)
    item = client.get(f"{URL}nearby/", params).data[0]
    assert item["description"] == ""
    assert item["distance"] == pytest.approx(21, abs=2)
    assert "reporter" not in item
    Report.objects.filter(pk=report.pk).update(status="verified")
    assert client.get(f"{URL}nearby/", params).data[0]["description"] == report.description


def test_reports_are_visible_to_the_right_people(make_report, client_for, citizen, operator, agent):
    report = make_report()
    url = f"{URL}{report.pk}/"
    assert client_for(report.reporter).get(url).status_code == 200
    assert client_for(operator).get(url).data["reporter"]["phone"] == report.reporter.phone
    assert client_for(citizen).get(url).status_code == 404
    assert client_for(agent).get(url).status_code == 404
    assert client_for(citizen).get(URL).data["count"] == 0


def test_filters(make_report, client_for, operator):
    make_report()
    make_report(category="fire", latitude=18.2)
    client = client_for(operator)

    def count(query):
        response = client.get(f"{URL}?{query}")
        assert response.status_code == 200
        return response.data["count"]

    assert count("category=fire") == 1
    assert count("category=fire&category=pothole") == 2
    assert count("group=road") == 1
    assert count("priority=critical") == 1
    assert count("overdue=true") == 0
    assert count("is_duplicate=false") == 2
    assert count("is_open=false") == 0
    assert count("bbox=-16,18.05,-15.9,18.1") == 1
    assert client.get(f"{URL}?bbox=1,2,3").status_code == 400
    assert client.get(f"{URL}?bbox=nan,1,2,3").status_code == 400


def test_map_returns_geojson_for_supervisors(make_report, client_for, operator, citizen):
    make_report()
    make_report()
    response = client_for(operator).get(f"{URL}map/")
    assert response.data["type"] == "FeatureCollection"
    assert len(response.data["features"]) == 1
    coordinates = response.data["features"][0]["geometry"]["coordinates"]
    assert list(coordinates) == pytest.approx([-15.975, 18.0866])
    assert client_for(citizen).get(f"{URL}map/").status_code == 403


def test_overdue_reports_are_escalated_once(make_report, chief, operator):
    report = make_report()
    assert escalate_overdue_reports() == 0
    Report.objects.filter(pk=report.pk).update(due_at=timezone.now() - timedelta(hours=1))
    assert escalate_overdue_reports() == 1
    assert escalate_overdue_reports() == 0
    alerts = Notification.objects.filter(kind="overdue_report")
    assert [alert.recipient for alert in alerts] == [chief]


def test_only_chiefs_edit_categories(client_for, operator, chief):
    url = "/api/v1/categories/pothole/"
    assert client_for(operator).patch(url, {"severity": 3}).status_code == 403
    assert client_for(chief).patch(url, {"severity": 3}).data["severity"] == 3
    assert client_for(chief).patch(url, {"severity": 9}).status_code == 400
