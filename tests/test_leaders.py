import pytest

from apps.accounts.models import User
from apps.notifications.models import Notification
from apps.operations.models import Team

from .conftest import PASSWORD
from .test_workflow import act

pytestmark = pytest.mark.django_db

REPORTS = "/api/v1/reports/"


@pytest.fixture
def desk(client_for, operator):
    return client_for(operator)


@pytest.fixture
def led_team(team, leader):
    team.leader = leader
    team.save()
    return team


def listed(client, **params):
    response = client.get(REPORTS, {"assigned_to_me": "true", **params})
    assert response.status_code == 200
    return {report["id"] for report in response.data["results"]}


def test_chief_creates_a_leader_and_gives_them_a_team(client_for, chief, operator, team):
    data = {"phone": "+22222999777", "full_name": "Sidi", "role": "leader"}
    client = client_for(chief)
    assert "password" in client.post("/api/v1/staff/", data, format="json").data
    data["password"] = PASSWORD
    assert client_for(operator).post("/api/v1/staff/", data, format="json").status_code == 403
    created = client.post("/api/v1/staff/", data, format="json")
    assert created.status_code == 201
    assert created.data["is_active"] is True

    url = f"/api/v1/teams/{team.pk}/"
    change = {"leader_id": created.data["id"]}
    assert client_for(operator).patch(url, change, format="json").status_code == 403
    assert client.patch(url, change, format="json").data["leader"]["full_name"] == "Sidi"
    assert client.patch(url, change, format="json").status_code == 200

    session = client_for().post(
        "/api/v1/auth/login/", {"phone": data["phone"], "password": PASSWORD}, format="json"
    )
    assert session.status_code == 200
    assert session.data["user"]["role"] == "leader"
    assert client.patch(url, {"leader_id": None}, format="json").data["leader"] is None


def test_a_leader_has_one_team_and_the_right_role(client_for, chief, led_team, leader, agent):
    client = client_for(chief)
    data = {"name": "Team South", "leader_id": str(leader.pk)}
    assert "leader_id" in client.post("/api/v1/teams/", data, format="json").data
    data["leader_id"] = str(agent.pk)
    assert "leader_id" in client.post("/api/v1/teams/", data, format="json").data


def test_leader_works_on_team_reports_and_sees_past_ones(
    make_report, desk, client_for, led_team, leader, make_photo
):
    report, other = make_report(), make_report(latitude=18.2)
    client = client_for(leader)
    assert listed(client) == set()
    assert client.get(f"{REPORTS}{report.pk}/").status_code == 404
    act(desk, report, "assign", {"team": led_team.pk})
    act(desk, other, "assign", {"team": led_team.pk})
    assert Notification.objects.filter(recipient=leader, kind="team_assignment").count() == 2
    both = {str(report.pk), str(other.pk)}
    assert listed(client, is_open="true") == both

    assert act(client, report, "start").data["status"] == "in_progress"
    resolved = act(client, report, "resolve", {"photos": [make_photo()]})
    assert resolved.data["status"] == "resolved"
    assert act(client, report, "close").status_code == 403
    assert act(desk, report, "close").data["status"] == "closed"

    assert listed(client, is_open="true") == {str(other.pk)}
    assert listed(client, is_open="false") == {str(report.pk)}
    detail = client.get(f"{REPORTS}{report.pk}/").data
    assert detail["status"] == "closed"
    assert detail["reporter"] is None


def test_report_assigned_to_the_leader_personally(
    make_report, desk, client_for, led_team, leader, agent
):
    report = make_report()
    assigned = act(desk, report, "assign", {"leader": leader.pk})
    assert assigned.data["assignment"]["team"] == led_team.pk
    assert assigned.data["assignment"]["assignee"]["id"] == str(leader.pk)
    assert listed(client_for(leader)) == {str(report.pk)}
    assert client_for(agent).get(f"{REPORTS}{report.pk}/").status_code == 404
    assert not Notification.objects.filter(recipient=agent).exists()
    assert act(client_for(leader), report, "start").status_code == 200


def test_assignment_needs_a_team_or_a_leader(make_report, desk, led_team, leader, make_user):
    report = make_report()
    idle = make_user(User.Role.LEADER)
    assert act(desk, report, "assign", {}).status_code == 400
    both = {"team": led_team.pk, "leader": leader.pk}
    assert act(desk, report, "assign", both).status_code == 400
    assert "leader" in act(desk, report, "assign", {"leader": idle.pk}).data


def test_leader_cannot_touch_reports_of_another_team(
    make_report, desk, client_for, led_team, make_user
):
    outsider = make_user(User.Role.LEADER)
    Team.objects.create(name="Team South", leader=outsider)
    report = make_report()
    own = make_report(reporter=outsider, latitude=18.2)
    for item in (report, own):
        act(desk, item, "assign", {"team": led_team.pk})
    client = client_for(outsider)
    assert listed(client) == set()
    assert act(client, report, "start").status_code == 404
    assert act(client, own, "start").status_code == 403
    assert act(client, report, "assign", {"team": led_team.pk}).status_code == 403


def test_changing_role_frees_the_team(client_for, chief, led_team, leader, agent):
    client = client_for(chief)
    data = {"role": "leader", "password": PASSWORD}
    assert client.patch(f"/api/v1/staff/{agent.pk}/", data).status_code == 200
    assert not led_team.members.exists()
    assert client.patch(f"/api/v1/staff/{leader.pk}/", {"role": "agent"}).status_code == 200
    led_team.refresh_from_db()
    assert led_team.leader is None
