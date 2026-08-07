from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("governance", "0001_initial")]

    operations = [
        migrations.AlterField(
            model_name="meeting",
            name="status",
            field=models.CharField(
                choices=[
                    ("draft", "Brouillon"),
                    ("planned", "Planifiée"),
                    ("held", "Tenue"),
                    ("minutes_draft", "PV en préparation"),
                    ("minutes_review", "PV à valider"),
                    ("minutes_approved", "PV validé"),
                    ("closed", "Clôturée"),
                    ("cancelled", "Annulée"),
                ],
                default="draft",
                max_length=30,
                verbose_name="statut",
            ),
        ),
    ]
