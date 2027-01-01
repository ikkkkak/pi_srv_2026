import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("operations", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="assignment",
            name="assignee",
            field=models.ForeignKey(
                blank=True,
                help_text="Set when the report is assigned to the team leader personally",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="team",
            name="leader",
            field=models.OneToOneField(
                blank=True,
                limit_choices_to={"role": "leader"},
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="led_team",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
