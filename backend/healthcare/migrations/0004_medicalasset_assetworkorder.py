import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("healthcare", "0003_insuranceclaim_claimactivity_insurancepolicy_and_more"),
        ("tenants", "0006_productbrandprofile"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="MedicalAsset",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("department", models.SlugField(max_length=64)),
                ("name", models.CharField(max_length=160)),
                ("category", models.CharField(max_length=64)),
                ("manufacturer", models.CharField(blank=True, max_length=120)),
                ("model", models.CharField(blank=True, max_length=120)),
                ("serial_number", models.CharField(max_length=100)),
                ("asset_tag", models.CharField(max_length=100)),
                ("location", models.CharField(blank=True, max_length=160)),
                ("purchase_date", models.DateField(blank=True, null=True)),
                ("purchase_value", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("warranty_end", models.DateField(blank=True, null=True)),
                ("amc_end", models.DateField(blank=True, null=True)),
                ("next_maintenance", models.DateField(blank=True, null=True)),
                ("next_calibration", models.DateField(blank=True, null=True)),
                ("status", models.CharField(choices=[("ACTIVE", "Active"), ("OUT_OF_SERVICE", "Out of service"), ("RETIRED", "Retired")], default="ACTIVE", max_length=16)),
                ("telemetry_enabled", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("branch", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="tenants.branch")),
            ],
        ),
        migrations.CreateModel(
            name="AssetWorkOrder",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("kind", models.CharField(choices=[("PREVENTIVE", "Preventive maintenance"), ("CORRECTIVE", "Breakdown repair"), ("CALIBRATION", "Calibration")], max_length=12)),
                ("status", models.CharField(choices=[("OPEN", "Open"), ("IN_PROGRESS", "In progress"), ("COMPLETED", "Completed"), ("CANCELLED", "Cancelled")], default="OPEN", max_length=12)),
                ("scheduled_date", models.DateField()),
                ("completed_date", models.DateField(null=True, blank=True)),
                ("vendor_name", models.CharField(blank=True, max_length=160)),
                ("reference", models.CharField(blank=True, max_length=100)),
                ("expenditure", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("notes", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("asset", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="work_orders", to="healthcare.medicalasset")),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddConstraint(
            model_name="medicalasset",
            constraint=models.UniqueConstraint(fields=("branch", "serial_number"), name="health_asset_serial_unique"),
        ),
        migrations.AddConstraint(
            model_name="medicalasset",
            constraint=models.UniqueConstraint(fields=("branch", "asset_tag"), name="health_asset_tag_unique"),
        ),
        migrations.AddConstraint(
            model_name="medicalasset",
            constraint=models.CheckConstraint(condition=models.Q(("purchase_value__gte", 0)), name="health_asset_value_nonnegative"),
        ),
        migrations.AddConstraint(
            model_name="assetworkorder",
            constraint=models.CheckConstraint(condition=models.Q(("expenditure__gte", 0)), name="health_asset_expenditure_nonnegative"),
        ),
        migrations.AddIndex(
            model_name="medicalasset",
            index=models.Index(fields=["branch", "department", "status"], name="health_asset_scope_idx"),
        ),
        migrations.AddIndex(
            model_name="medicalasset",
            index=models.Index(fields=["next_maintenance"], name="health_asset_next_maint_idx"),
        ),
        migrations.AddIndex(
            model_name="medicalasset",
            index=models.Index(fields=["next_calibration"], name="health_asset_next_cal_idx"),
        ),
        migrations.AddIndex(
            model_name="assetworkorder",
            index=models.Index(fields=["scheduled_date", "status"], name="health_asset_work_idx"),
        ),
    ]
