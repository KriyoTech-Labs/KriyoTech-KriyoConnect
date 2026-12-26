from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("healthcare", "0004_medicalasset_assetworkorder"),
    ]

    operations = [
        migrations.AddField(
            model_name="assetworkorder",
            name="version",
            field=models.PositiveIntegerField(default=1),
        ),
    ]
