from django.db import migrations

CATEGORIES = [
    ("pothole", "road", "Nid-de-poule", "حفرة في الطريق", "Pothole", 2, 168, 30),
    (
        "road-collapse",
        "road",
        "Affaissement de chaussée",
        "انهيار في الطريق",
        "Road collapse",
        4,
        24,
        60,
    ),
    ("flooded-road", "road", "Route inondée", "طريق مغمور بالمياه", "Flooded road", 4, 24, 150),
    (
        "sand-on-road",
        "road",
        "Ensablement de la route",
        "رمال على الطريق",
        "Sand on the road",
        3,
        72,
        150,
    ),
    (
        "damaged-sign",
        "road",
        "Signalisation endommagée",
        "إشارة مرور متضررة",
        "Damaged road sign",
        2,
        120,
        25,
    ),
    (
        "broken-light",
        "road",
        "Éclairage public en panne",
        "عطل في الإنارة العمومية",
        "Broken street light",
        1,
        240,
        25,
    ),
    ("obstacle", "incident", "Obstacle dangereux", "عائق خطير", "Dangerous obstacle", 3, 24, 40),
    ("water-leak", "incident", "Fuite d'eau", "تسرب مياه", "Water leak", 2, 72, 50),
    ("other", "incident", "Autre incident", "حادث آخر", "Other incident", 2, 120, 25),
    ("fire", "emergency", "Incendie", "حريق", "Fire", 5, 2, 150),
    ("road-accident", "emergency", "Accident de la route", "حادث سير", "Road accident", 5, 2, 100),
    (
        "electrical-hazard",
        "emergency",
        "Danger électrique",
        "خطر كهربائي",
        "Electrical hazard",
        5,
        4,
        50,
    ),
    (
        "people-at-risk",
        "emergency",
        "Personnes en danger",
        "أشخاص في خطر",
        "People at risk",
        5,
        1,
        100,
    ),
]


def create_categories(apps, schema_editor):
    Category = apps.get_model("reports", "Category")
    fields = (
        "group",
        "name_fr",
        "name_ar",
        "name_en",
        "severity",
        "response_hours",
        "duplicate_radius",
    )
    for code, *values in CATEGORIES:
        Category.objects.get_or_create(code=code, defaults=dict(zip(fields, values, strict=True)))


class Migration(migrations.Migration):
    dependencies = [("reports", "0001_initial")]

    operations = [migrations.RunPython(create_categories, migrations.RunPython.noop)]
