"""PostgreSQL defense in depth against ORM/raw-SQL audit mutation.

SQLite development retains the model guard only. Production DB roles must also
deny TRUNCATE, trigger disabling and DDL on this table.
"""
from django.db import migrations


def install(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute("""
        CREATE FUNCTION platform_audit_append_only() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Platform audit records are append-only';
        END;
        $$;
        CREATE TRIGGER platform_audit_no_mutation
        BEFORE UPDATE OR DELETE ON admin_console_adminauditlog
        FOR EACH ROW EXECUTE FUNCTION platform_audit_append_only();
    """)


def uninstall(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute("""
        DROP TRIGGER IF EXISTS platform_audit_no_mutation ON admin_console_adminauditlog;
        DROP FUNCTION IF EXISTS platform_audit_append_only();
    """)


class Migration(migrations.Migration):
    dependencies = [('admin_console', '0040_platform_control_plane')]
    operations = [migrations.RunPython(install, uninstall)]
