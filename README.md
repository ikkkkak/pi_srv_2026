# Balagh server

Balagh (بلاغ, "report") lets citizens report damaged roads, incidents and emergencies from a mobile app. Operators triage the reports from a web interface, and field teams resolve them with photo evidence. This repository contains the REST API used by both applications.

## Main features

- **Grouped duplicates**: a new report close to an open one of the same category is linked to it. Citizens can also confirm an existing report instead of sending a new one.
- **Explainable priority**: each report has a score based on severity, people in danger and confirmations. The score sets the level and the response deadline.
- **Escalation**: open reports past their deadline are flagged and sent to the chiefs.
- **Photo evidence**: a team cannot resolve a report without an "after" photo, and an operator must approve it.
- **Reliable mobile uploads**: a retried upload with the same `client_ref` is saved only once.
- **Privacy**: photo metadata is removed, citizens never see who sent a report, and unverified text and photos stay hidden from other citizens.
- **Three languages**: categories, SMS codes and notifications are available in French, Arabic and English.

## Technologies

Django 5.2, Django REST Framework, PostgreSQL with PostGIS, JWT, OpenAPI 3 (drf-spectacular), Redis, Docker, pytest.

## Quick start with Docker

```bash
docker compose up --build
```

The interactive documentation is at `http://localhost:8000/api/docs/`, and the OpenAPI file is [docs/openapi.yaml](docs/openapi.yaml).

## Sign-in with a one-time code

Citizens and agents sign in with a 6-digit code. The server generates, returns and checks the codes itself, without an external OTP service.

Request a code (`language` is optional: `fr`, `ar` or `en`):

```http
POST /api/v1/auth/code/request/
Content-Type: application/json

{"phone": "+22222111222", "language": "fr"}
```

The `202` response contains the code, whether or not the number has an account:

```json
{"detail": "Use this code to sign in.", "code": "123456"}
```

Then verify the code:

```http
POST /api/v1/auth/code/verify/
Content-Type: application/json

{"phone": "+22222111222", "code": "123456"}
```

The `200` response contains `access`, `refresh`, `user` and `is_new_user`. A wrong, expired or already used code returns `400`.

- A code is valid for 5 minutes, works once and is blocked after 5 wrong attempts.
- Only the last code issued for a number is accepted, and only its hash is stored.
- A number can request one code per minute and 5 per hour; beyond that the response is `429` with a `Retry-After` header.
- Because the code is returned to whoever asks for it, it does not prove that the caller owns the phone number.
- The message is also passed to `SMS_BACKEND`, which writes it to the server log by default.

Team leaders, operators and chiefs cannot use a code. They sign in with a password on `POST /api/v1/auth/login/`.

## User accounts

Chiefs can read all accounts, citizens included. Send the access token in the `Authorization: Bearer <access>` header.

| Endpoint | Description |
| --- | --- |
| `GET /api/v1/users/` | Paginated list of accounts |
| `GET /api/v1/users/{id}/` | One account |

The list accepts `role`, `is_active`, `language`, `search` (name or phone), `ordering` (`full_name`, `created_at`, `last_login`, with `-` to reverse), `page` and `page_size` (100 at most):

```http
GET /api/v1/users/?role=citizen&is_active=true&search=aicha&ordering=-created_at
```

These endpoints are read-only. Agent, team leader, operator and chief accounts are managed on `/api/v1/staff/`.

## Team leaders

Each team can have one leader, and a leader has one team. The role is `leader`.

1. A chief creates the account on `POST /api/v1/staff/`:

   ```json
   {"phone": "+22222999777", "full_name": "Sidi", "role": "leader", "password": "a-strong-password"}
   ```

2. The chief gives the leader a team on `PATCH /api/v1/teams/{id}/` (`null` removes the leader):

   ```json
   {"leader_id": "<user id>"}
   ```

3. An operator or a chief assigns a report on `POST /api/v1/reports/{id}/assign/`, to the whole team or to the leader personally. The agents of the team do not see a report assigned to the leader:

   ```json
   {"team": "<team id>", "instructions": "Bring cones"}
   ```

   ```json
   {"leader": "<user id>"}
   ```

The leader signs in with a password and uses these endpoints:

| Endpoint | Description |
| --- | --- |
| `GET /api/v1/reports/?assigned_to_me=true&is_open=true` | Current reports of the leader and the team |
| `GET /api/v1/reports/?assigned_to_me=true&is_open=false` | Past reports: resolved or closed |
| `GET /api/v1/reports/{id}/` | One report with its photos, timeline and assignment |
| `POST /api/v1/reports/{id}/start/` | `assigned` to `in_progress` |
| `POST /api/v1/reports/{id}/resolve/` | `in_progress` to `resolved`, with at least one photo (`multipart/form-data`) |

An operator or a chief then closes the report, or sends it back to the team. A report moved to another team disappears from the list of the first one.
