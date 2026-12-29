import pytest

from apps.accounts.models import User
from apps.notifications.models import Notification
from apps.operations.models import Assignment, Team

pytestmark = pytest.mark.django_db


def act(client, report, name, data=None, **options):
    return client.post(f"/api/v1/reports/{report.pk}/{name}/", data, **options)


@pytest.fixture
def desk(client_for, operator):
    return client_for(operator)


@pytest.fixture
def field(client_for, agent):
    return client_for(agent)


def test_full_life_of_a_report(make_report, desk, field, client_for, team, make_photo):
    report = make_report()
    duplicate = make_report()
    assert act(desk, report, "verify").data["status"] == "verified"
    assigned = act(desk, report, "assign", {"team": team.pk, "instructions": "Bring cones"})
    assert assigned.data["status"] == "assigned"
    assert assigned.data["assignment"]["team_name"] == team.name
    assert act(field, report, "start").data["status"] == "in_progress"
    assert act(field, report, "resolve", {"note": "Done"}).status_code == 400
    resolved = act(field, report, "resolve", {"photos": [make_photo()]})
    assert resolved.data["status"] == "resolved"
    assert act(desk, report, "send-back", {"reason": "Blurry"}).data["resolved_at"] is None
    act(field, report, "resolve", {"photos": [make_photo()]})
    assert act(desk, report, "close").data["status"] == "closed"

    seen = client_for(duplicate.reporter).get(f"/api/v1/reports/{duplicate.pk}/").data
    assert seen["status"] == "closed"
    assert [photo["kind"] for photo in seen["photos"]] == ["after", "after"]
    steps = [event["type"] for event in seen["timeline"]]
    assert steps[:3] == ["created", "grouped", "verified"]
    assert "returned" not in steps
    assert all(event["actor"] is None for event in seen["timeline"])
    assert seen["assignment"] is None
    for reporter in (report.reporter, duplicate.reporter):
        assert Notification.objects.filter(recipient=reporter, kind="report_resolved").exists()


def test_steps_cannot_be_skipped(make_report, desk, field, team):
    report = make_report()
    assert act(desk, report, "close").status_code == 409
    act(desk, report, "assign", {"team": team.pk})
    assert act(desk, report, "verify").status_code == 409


def test_roles_are_enforced(make_report, desk, field, client_for, team):
    report = make_report()
    reporter = client_for(report.reporter)
    assert act(reporter, report, "verify").status_code == 403
    assert act(field, report, "assign", {"team": team.pk}).status_code == 403
    act(desk, report, "assign", {"team": team.pk})
    assert act(desk, report, "start").status_code == 403


def test_another_team_cannot_work_on_the_report(make_report, desk, client_for, team, make_user):
    outsider = make_user(User.Role.AGENT)
    report = make_report(reporter=outsider)
    act(desk, report, "assign", {"team": team.pk})
    assert act(client_for(outsider), report, "start").status_code == 403


def test_reassignment_keeps_history(make_report, desk, field, client_for, team, make_user):
    other_agent = make_user(User.Role.AGENT)
    other = Team.objects.create(name="Team South")
    other.members.add(other_agent)
    report = make_report()
    act(desk, report, "assign", {"team": team.pk})
    act(field, report, "start")
    assert act(desk, report, "assign", {"team": other.pk}).data["status"] == "assigned"
    assert Assignment.objects.filter(report=report).count() == 2
    assert field.get(f"/api/v1/reports/{report.pk}/").status_code == 404
    assert act(client_for(other_agent), report, "start").status_code == 200


def test_empty_team_cannot_be_assigned(make_report, desk):
    empty = Team.objects.create(name="Empty")
    assert act(desk, make_report(), "assign", {"team": empty.pk}).status_code == 400


def test_rejection_releases_grouped_reports(make_report, desk):
    primary, second, third = make_report(), make_report(), make_report()
    act(desk, primary, "verify")
    assert act(desk, primary, "reject", {"reason": "Not a real place"}).status_code == 200
    for report in (primary, second, third):
        report.refresh_from_db()
    assert primary.status == "rejected"
    assert (second.status, second.duplicate_of, second.confirmation_count) == (
        "submitted",
        None,
        1,
    )
    assert (third.status, third.duplicate_of) == ("submitted", second)


def test_released_emergency_alerts_supervisors_again(make_report, desk, operator):
    primary, second = make_report(category="fire"), make_report(category="fire")
    act(desk, primary, "reject", {"reason": "False alarm"})
    alerts = Notification.objects.filter(recipient=operator, kind="critical_report")
    assert set(alerts.values_list("report", flat=True)) == {primary.pk, second.pk}


def test_merge_and_split(make_report, desk, client_for, citizen):
    primary = make_report()
    report = make_report(latitude=18.0880)
    child = make_report(latitude=18.0880)
    client_for(citizen).post(f"/api/v1/reports/{report.pk}/confirm/")

    assert act(desk, report, "merge", {"primary": primary.pk}).status_code == 200
    primary.refresh_from_db()
    child.refresh_from_db()
    assert primary.confirmation_count == 3
    assert child.duplicate_of == primary
    assert act(desk, report, "verify").status_code == 409

    assert act(desk, report, "split").data["duplicate_of"] is None
    primary.refresh_from_db()
    assert primary.confirmation_count == 2
    assert act(desk, primary, "merge", {"primary": primary.pk}).status_code == 409


def test_notifications_use_the_language_of_the_user(make_report, make_user, desk, client_for):
    reporter = make_user(language="en")
    report = make_report(reporter=reporter)
    act(desk, report, "verify")
    client = client_for(reporter)
    url = "/api/v1/notifications/"
    notification = client.get(url).data["results"][0]
    assert notification["message"] == f"Your report {report.reference} has been verified."
    assert client.get(f"{url}unread-count/").data == {"unread": 1}
    assert client.post(f"{url}{notification['id']}/read/").data["read_at"]
    assert client.get(f"{url}?unread=true").data["count"] == 0
    assert desk.post(f"{url}{notification['id']}/read/").status_code == 404


def test_teams_only_accept_agents(client_for, chief, operator, citizen, agent):
    client = client_for(chief)
    data = {"name": "Team East", "member_ids": [str(citizen.pk)]}
    assert client.post("/api/v1/teams/", data, format="json").status_code == 400
    data["member_ids"] = [str(agent.pk)]
    assert client.post("/api/v1/teams/", data, format="json").status_code == 201
    assert client_for(operator).post("/api/v1/teams/", data, format="json").status_code == 403
    assert client_for(operator).get("/api/v1/teams/").data["count"] == 1
