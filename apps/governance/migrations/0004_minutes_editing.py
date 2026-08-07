from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("governance", "0003_progressupdate_comment_optional"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="meeting",
            name="minutes_conclusion",
            field=models.TextField(blank=True, verbose_name="conclusion du procès-verbal"),
        ),
        migrations.CreateModel(
            name="MinutesRevision",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("agenda", models.TextField(blank=True, verbose_name="objectifs et ordre du jour")),
                ("summary", models.TextField(blank=True, verbose_name="activités et échanges")),
                ("conclusion", models.TextField(blank=True, verbose_name="conclusion")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("author", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="minutes_revisions", to=settings.AUTH_USER_MODEL)),
                ("meeting", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="minutes_revisions", to="governance.meeting")),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]
