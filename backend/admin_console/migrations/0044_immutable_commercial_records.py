from django.db import migrations


def install(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute("""
        CREATE FUNCTION platform_commercial_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Published commercial records are immutable'; END;
        $$;
        CREATE TRIGGER platform_plan_version_immutable BEFORE UPDATE OR DELETE
        ON admin_console_planversion FOR EACH ROW EXECUTE FUNCTION platform_commercial_append_only();
        CREATE TRIGGER platform_usage_event_immutable BEFORE UPDATE OR DELETE
        ON admin_console_usageevent FOR EACH ROW EXECUTE FUNCTION platform_commercial_append_only();
    """)


def uninstall(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute("""
        DROP TRIGGER IF EXISTS platform_plan_version_immutable ON admin_console_planversion;
        DROP TRIGGER IF EXISTS platform_usage_event_immutable ON admin_console_usageevent;
        DROP FUNCTION IF EXISTS platform_commercial_append_only();
    """)


class Migration(migrations.Migration):
    dependencies = [('admin_console', '0043_versioned_plans_usage')]
    operations = [migrations.RunPython(install, uninstall)]
