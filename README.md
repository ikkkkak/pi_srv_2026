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
