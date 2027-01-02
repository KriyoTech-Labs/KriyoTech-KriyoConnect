from django.db import migrations, models
import django.db.models.deletion
import uuid


class Migration(migrations.Migration):

    dependencies = [("fleet_billing", "0008_tripprofitabilitysummary_fuel_efficiency")]

    operations = [
        # Add toll fields to TripProfitabilitySummary
        migrations.AddField(
            model_name="tripprofitabilitysummary",
            name="toll_per_km",
            field=models.DecimalField(
                blank=True, decimal_places=2, max_digits=14, null=True
            ),
        ),
        migrations.AddField(
            model_name="tripprofitabilitysummary",
            name="toll_transactions_count",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="tripprofitabilitysummary",
            name="toll_vs_expense_line_diff",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text="Difference between FleetTollTransaction total and TripExpenseLine TOLL category amount",
                max_digits=14,
                null=True,
            ),
        ),
        # Create LaneTollSummary model
        migrations.CreateModel(
            name="LaneTollSummary",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                (
                    "lane_key",
                    models.CharField(
                        help_text="Normalized origin|destination lane key", max_length=360
                    ),
                ),
                (
                    "origin",
                    models.CharField(max_length=180),
                ),
                (
                    "destination",
                    models.CharField(max_length=180),
                ),
                ("period_start", models.DateField()),
                ("period_end", models.DateField()),
                ("trip_count", models.PositiveIntegerField(default=0)),
                ("trips_with_tolls", models.PositiveIntegerField(default=0)),
                (
                    "total_toll_amount",
                    models.DecimalField(
                        decimal_places=2, default="0.00", max_digits=18
                    ),
                ),
                (
                    "total_distance_km",
                    models.DecimalField(
                        decimal_places=2, default="0.00", max_digits=14
                    ),
                ),
                (
                    "avg_toll_per_trip",
                    models.DecimalField(
                        decimal_places=2, default="0.00", max_digits=14
                    ),
                ),
                (
                    "toll_per_km",
                    models.DecimalField(
                        blank=True, decimal_places=2, max_digits=14, null=True
                    ),
                ),
                (
                    "toll_plaza_breakdown",
                    models.JSONField(default=dict, blank=True),
                ),
                ("trips_without_tolls", models.PositiveIntegerField(default=0)),
                (
                    "estimated_missing_toll_amount",
                    models.DecimalField(
                        default="0.00",
                        help_text="Estimated toll amount missing based on lane average toll per km",
                        max_digits=18,
                        decimal_places=2,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "tenant",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="lane_toll_summaries",
                        to="tenants.tenant",
                    ),
                ),
            ],
            options={
                "db_table": "fleet_lanetollsummary",
                "app_label": "fleet_billing",
                "constraints": [
                    models.UniqueConstraint(
                        fields=("tenant", "lane_key", "period_start", "period_end"),
                        name="uniq_lane_toll_summary",
                    ),
                ],
                "indexes": [
                    models.Index(
                        fields=("tenant", "lane_key", "period_start", "period_end"),
                        name="lane_toll_lane_period_idx",
                    ),
                    models.Index(
                        fields=("tenant", "toll_per_km"),
                        name="lane_toll_toll_per_km_idx",
                    ),
                ],
            },
        ),
    ]
