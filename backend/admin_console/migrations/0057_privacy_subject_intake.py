from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('admin_console', '0056_private_support_attachments')]
    operations = [migrations.AddField(
        model_name='gdprrequest', name='submitted_by_subject', field=models.BooleanField(default=False),
    )]
