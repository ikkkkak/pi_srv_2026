import re
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts.models import PhoneCode, User
from apps.accounts.sms import MemorySMSBackend

from .conftest import PASSWORD

pytestmark = pytest.mark.django_db

PHONE = "+22222111222"


def request_code(client, phone=PHONE):
    response = client.post("/api/v1/auth/code/request/", {"phone": phone})
    code = None
    if MemorySMSBackend.outbox:
        code = re.search(r"\d{6}", MemorySMSBackend.outbox[-1][1]).group()
    return response, code


def verify(client, code, phone=PHONE):
    return client.post("/api/v1/auth/code/verify/", {"phone": phone, "code": code})


def test_first_sign_in_creates_a_citizen(client_for):
    client = client_for()
    response, code = request_code(client, "22 11 12 22")
    assert response.status_code == 202
    session = verify(client, code)
    assert session.status_code == 200
    assert session.data["is_new_user"] is True
    assert session.data["user"]["role"] == "citizen"
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {session.data['access']}")
    assert client.get("/api/v1/me/").data["phone"] == PHONE


def test_code_is_not_stored_in_clear_and_works_once(client_for):
    client = client_for()
    _, code = request_code(client)
    assert code not in PhoneCode.objects.get().code_hash
    assert verify(client, code).status_code == 200
    assert verify(client, code).status_code == 400


def test_code_is_blocked_after_too_many_attempts(client_for, settings):
    client = client_for()
    _, code = request_code(client)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(settings.OTP_MAX_ATTEMPTS):
        assert verify(client, wrong).status_code == 400
    assert verify(client, code).status_code == 400


def test_expired_code_is_refused(client_for):
    client = client_for()
    _, code = request_code(client)
    PhoneCode.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
    assert verify(client, code).status_code == 400


def test_code_cannot_be_requested_twice_in_a_row(client_for):
    client = client_for()
    request_code(client)
    response, _ = request_code(client)
    assert response.status_code == 429
    assert "Retry-After" in response.headers


def test_invalid_phone_is_refused(client_for):
    response, _ = request_code(client_for(), "123")
    assert response.status_code == 400


def test_supervisors_cannot_use_a_code(client_for, operator):
    response, code = request_code(client_for(), operator.phone)
    assert response.status_code == 202
    assert code is None
    assert verify(client_for(), response.data["code"], operator.phone).status_code == 400


def test_password_sign_in_is_reserved_for_supervisors(client_for, operator, agent):
    agent.set_password(PASSWORD)
    agent.save()
    client = client_for()
    url = "/api/v1/auth/login/"
    assert client.post(url, {"phone": operator.phone, "password": PASSWORD}).status_code == 200
    assert client.post(url, {"phone": operator.phone, "password": "wrong"}).status_code == 403
    assert client.post(url, {"phone": agent.phone, "password": PASSWORD}).status_code == 403


def test_logout_revokes_the_refresh_token(client_for, operator):
    client = client_for()
    session = client.post(
        "/api/v1/auth/login/", {"phone": operator.phone, "password": PASSWORD}
    ).data
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {session['access']}")
    data = {"refresh": session["refresh"]}
    assert client.post("/api/v1/auth/logout/", data).status_code == 204
    assert client.post("/api/v1/auth/refresh/", data).status_code == 401


def test_users_cannot_change_their_own_role(client_for, citizen):
    client = client_for(citizen)
    response = client.patch("/api/v1/me/", {"role": "chief", "full_name": "Aicha"})
    assert response.status_code == 200
    citizen.refresh_from_db()
    assert citizen.role == User.Role.CITIZEN
    assert citizen.full_name == "Aicha"


def test_only_chiefs_manage_staff(client_for, chief, operator):
    data = {
        "phone": "+22222999888",
        "full_name": "New operator",
        "role": "operator",
        "password": PASSWORD,
    }
    assert client_for(operator).post("/api/v1/staff/", data).status_code == 403
    response = client_for(chief).post("/api/v1/staff/", data)
    assert response.status_code == 201
    assert "password" not in response.data
    assert User.objects.get(phone=data["phone"]).check_password(PASSWORD)


def test_operator_account_needs_a_password(client_for, chief):
    data = {"phone": "+22222999888", "full_name": "New operator", "role": "operator"}
    assert "password" in client_for(chief).post("/api/v1/staff/", data).data


def test_chief_cannot_disable_own_account(client_for, chief):
    url = f"/api/v1/staff/{chief.pk}/"
    assert client_for(chief).patch(url, {"is_active": False}).status_code == 400


def test_code_sign_in_with_json(client_for):
    client = client_for()
    url = "/api/v1/auth/code/request/"
    response = client.post(url, {"phone": PHONE, "language": "ar"}, format="json")
    assert response.status_code == 202
    code = re.search(r"\d{6}", MemorySMSBackend.outbox[-1][1]).group()
    assert response.data["code"] == code
    url = "/api/v1/auth/code/verify/"
    session = client.post(url, {"phone": PHONE, "code": code}, format="json")
    assert session.status_code == 200
    assert session.data["access"] and session.data["refresh"]
    assert client.post(url, {"phone": PHONE}, format="json").status_code == 400


def test_only_the_last_code_works(client_for):
    client = client_for()
    _, first = request_code(client)
    PhoneCode.objects.update(created_at=timezone.now() - timedelta(minutes=2))
    _, last = request_code(client)
    if first != last:
        assert verify(client, first).status_code == 400
    assert verify(client, last).status_code == 200


def test_only_chiefs_list_users(client_for, chief, operator, leader, agent, citizen):
    url = "/api/v1/users/"
    assert client_for().get(url).status_code == 401
    for user in (citizen, agent, leader, operator):
        assert client_for(user).get(url).status_code == 403
        assert client_for(user).get(f"{url}{chief.pk}/").status_code == 403
    response = client_for(chief).get(url)
    assert response.status_code == 200
    assert response.data["count"] == 5
    assert {user["role"] for user in response.data["results"]} == set(User.Role.values)
    assert "password" not in response.data["results"][0]


def test_users_can_be_filtered_and_searched(client_for, chief, operator, make_user):
    aicha = make_user(full_name="Aicha")
    make_user(full_name="Sidi", is_active=False)
    client = client_for(chief)
    url = "/api/v1/users/"
    assert client.get(url, {"role": "citizen"}).data["count"] == 2
    assert client.get(url, {"is_active": "false"}).data["count"] == 1
    for search in ("aicha", aicha.phone):
        results = client.get(url, {"search": search}).data["results"]
        assert [user["id"] for user in results] == [str(aicha.pk)]
    page = client.get(url, {"page_size": 1}).data
    assert len(page["results"]) == 1
    assert page["next"]


def test_users_endpoint_is_read_only(client_for, chief, citizen):
    client = client_for(chief)
    url = f"/api/v1/users/{citizen.pk}/"
    assert client.get(url).data["phone"] == citizen.phone
    assert client.patch(url, {"role": "chief"}).status_code == 405
    assert client.delete(url).status_code == 405
