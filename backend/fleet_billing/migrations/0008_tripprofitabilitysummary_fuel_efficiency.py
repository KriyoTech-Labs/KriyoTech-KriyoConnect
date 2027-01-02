from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("fleet_billing", "0007_tripprofitabilitysummary_load_efficiency")]

    operations = [
        migrations.AddField(
            model_name="tripprofitabilitysummary",
            name="fuel_cost_per_km",
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=14, null=True
            ),
        ),
        migrations.AddField(
            model_name="tripprofitabilitysummary",
            name="fuel_efficiency_vs_expected_pct",
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=7, null=True
            ),
        ),
        migrations.AddField(
            model_name="tripprofitabilitysummary",
            name="fuel_litres_total",
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=12, null=True
            ),
        ),
        migrations.AddField(
            model_name="tripprofitabilitysummary",
            name="fuel_price_per_litre",
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=10, null=True
            ),
        ),
    ]
