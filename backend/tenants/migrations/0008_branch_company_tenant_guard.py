from django.db import migrations


def install(apps, schema_editor):
    if schema_editor.connection.vendor == 'postgresql':
        schema_editor.execute('ALTER TABLE tenants_branch ADD CONSTRAINT branch_company_same_tenant FOREIGN KEY (legal_company_id, tenant_id) REFERENCES tenants_legalcompany (id, tenant_id) DEFERRABLE INITIALLY DEFERRED')


def uninstall(apps, schema_editor):
    if schema_editor.connection.vendor == 'postgresql':
        schema_editor.execute('ALTER TABLE tenants_branch DROP CONSTRAINT IF EXISTS branch_company_same_tenant')


class Migration(migrations.Migration):
    dependencies = [('tenants', '0007_legal_companies')]
    operations = [migrations.RunPython(install, uninstall)]
