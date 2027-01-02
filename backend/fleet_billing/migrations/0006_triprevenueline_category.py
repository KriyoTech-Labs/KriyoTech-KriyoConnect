from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("fleet_billing", "0005_analytics_indexes")]

    operations = [
        migrations.AddField(
            model_name="triprevenueline",
            name="category",
            field=models.CharField(
                choices=[
                    ("FREIGHT", "Freight"),
                    ("DETENTION", "Detention"),
                    ("ADDITIONAL_SERVICE", "Additional Service"),
                ],
                default="ADDITIONAL_SERVICE",
                max_length=24,
            ),
        ),
    ]
