from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [("fleet_billing", "0006_triprevenueline_category")]

    operations = [
        migrations.AddField(
            model_name="tripprofitabilitysummary",
            name="actual_load_quantity",
            field=models.DecimalField(
                blank=True, decimal_places=3, max_digits=12, null=True
            ),
        ),
        migrations.AddField(
            model_name="tripprofitabilitysummary",
            name="capacity_utilization_pct",
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=7, null=True
            ),
        ),
        migrations.AddField(
            model_name="tripprofitabilitysummary",
            name="load_unit",
            field=models.CharField(blank=True, max_length=32),
        ),
        migrations.AddField(
            model_name="tripprofitabilitysummary",
            name="revenue_per_ton_km",
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=14, null=True
            ),
        ),
    ]
