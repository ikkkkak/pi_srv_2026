from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="user",
            name="role",
            field=models.CharField(
                choices=[
                    ("citizen", "Citizen"),
                    ("agent", "Field agent"),
                    ("leader", "Team leader"),
                    ("operator", "Operator"),
                    ("chief", "Chief"),
                ],
                db_index=True,
                default="citizen",
                max_length=10,
            ),
        ),
    ]
