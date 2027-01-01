"""Preserve organization and legal-company identity behind existing books."""
from django.db import migrations


def install(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute("""
        CREATE FUNCTION platform_branch_books_guard() RETURNS trigger
        LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
        BEGIN
            IF NEW.tenant_id IS DISTINCT FROM OLD.tenant_id THEN
                RAISE EXCEPTION 'Branches cannot move between organizations' USING ERRCODE='23514';
            END IF;
            IF (NEW.legal_company_id IS DISTINCT FROM OLD.legal_company_id OR NEW.code IS DISTINCT FROM OLD.code)
               AND (EXISTS(SELECT 1 FROM ledger_account WHERE branch_id=OLD.id)
                 OR EXISTS(SELECT 1 FROM ledger_fiscalperiod WHERE branch_id=OLD.id)
                 OR EXISTS(SELECT 1 FROM ledger_journalentry WHERE branch_id=OLD.id)) THEN
                RAISE EXCEPTION 'Branch accounting records require an explicit books migration' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER platform_branch_books_guard
        BEFORE UPDATE OF tenant_id, legal_company_id, code ON tenants_branch
        FOR EACH ROW EXECUTE FUNCTION platform_branch_books_guard();

        CREATE FUNCTION platform_company_books_guard() RETURNS trigger
        LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
        BEGIN
            IF NEW.tenant_id IS DISTINCT FROM OLD.tenant_id THEN
                RAISE EXCEPTION 'Legal companies cannot move between organizations' USING ERRCODE='23514';
            END IF;
            IF NEW.currency IS DISTINCT FROM OLD.currency AND EXISTS(
                SELECT 1 FROM ledger_journalentry entry
                JOIN tenants_branch branch ON entry.branch_id=branch.id
                WHERE branch.legal_company_id=OLD.id) THEN
                RAISE EXCEPTION 'Company currency requires an explicit accounting migration' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER platform_company_books_guard
        BEFORE UPDATE OF tenant_id, currency ON tenants_legalcompany
        FOR EACH ROW EXECUTE FUNCTION platform_company_books_guard();
    """)


def uninstall(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute("""
        DROP TRIGGER IF EXISTS platform_branch_books_guard ON tenants_branch;
        DROP FUNCTION IF EXISTS platform_branch_books_guard();
        DROP TRIGGER IF EXISTS platform_company_books_guard ON tenants_legalcompany;
        DROP FUNCTION IF EXISTS platform_company_books_guard();
    """)


class Migration(migrations.Migration):
    dependencies = [('tenants', '0008_branch_company_tenant_guard'), ('ledger', '0002_analytics_indexes')]
    operations = [migrations.RunPython(install, uninstall)]
