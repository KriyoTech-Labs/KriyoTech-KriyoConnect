from django.db import migrations


def install(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute('''
        ALTER TABLE ledger_account ADD CONSTRAINT ledger_account_company_tenant_fk
            FOREIGN KEY (legal_company_id, tenant_id) REFERENCES tenants_legalcompany(id, tenant_id);
        ALTER TABLE ledger_fiscalperiod ADD CONSTRAINT ledger_period_company_tenant_fk
            FOREIGN KEY (legal_company_id, tenant_id) REFERENCES tenants_legalcompany(id, tenant_id);
        CREATE FUNCTION ledger_company_scope_guard() RETURNS trigger LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
        BEGIN
            IF TG_OP = 'UPDATE' AND NEW.legal_company_id IS DISTINCT FROM OLD.legal_company_id THEN
                RAISE EXCEPTION 'An existing ledger record cannot change company scope' USING ERRCODE='23514';
            END IF;
            IF NEW.legal_company_id IS NULL THEN RETURN NEW; END IF;
            PERFORM id FROM tenants_tenant WHERE id=NEW.tenant_id FOR UPDATE;
            IF TG_TABLE_NAME = 'ledger_fiscalperiod' THEN
                IF TG_OP = 'UPDATE' AND (OLD.period_start, OLD.period_end, OLD.fiscal_year, OLD.name)
                    IS DISTINCT FROM (NEW.period_start, NEW.period_end, NEW.fiscal_year, NEW.name) THEN
                    RAISE EXCEPTION 'Company fiscal period boundaries are fixed' USING ERRCODE='23514';
                END IF;
                IF EXISTS (SELECT 1 FROM ledger_fiscalperiod p WHERE p.legal_company_id=NEW.legal_company_id
                    AND p.id<>NEW.id AND p.period_start<=NEW.period_end AND p.period_end>=NEW.period_start) THEN
                    RAISE EXCEPTION 'Company fiscal periods cannot overlap' USING ERRCODE='23514';
                END IF;
            ELSE
                IF TG_OP = 'UPDATE' AND (OLD.code, OLD.account_type, OLD.normal_balance, OLD.parent_id)
                    IS DISTINCT FROM (NEW.code, NEW.account_type, NEW.normal_balance, NEW.parent_id) THEN
                    RAISE EXCEPTION 'Company account classification is fixed' USING ERRCODE='23514';
                END IF;
                IF NEW.opening_balance<>0 OR (NEW.parent_id IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM ledger_account a WHERE a.id=NEW.parent_id AND a.legal_company_id=NEW.legal_company_id
                    AND a.tenant_id=NEW.tenant_id AND a.account_type=NEW.account_type)) THEN
                    RAISE EXCEPTION 'Company account opening balance or hierarchy is invalid' USING ERRCODE='23514';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER ledger_account_company_scope BEFORE INSERT OR UPDATE ON ledger_account
            FOR EACH ROW EXECUTE FUNCTION ledger_company_scope_guard();
        CREATE TRIGGER ledger_period_company_scope BEFORE INSERT OR UPDATE ON ledger_fiscalperiod
            FOR EACH ROW EXECUTE FUNCTION ledger_company_scope_guard();
        CREATE FUNCTION ledger_evidence_guard() RETURNS trigger LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
        BEGIN
            IF TG_OP <> 'INSERT' THEN RAISE EXCEPTION 'Company book evidence is append-only' USING ERRCODE='23514'; END IF;
            IF NOT EXISTS (SELECT 1 FROM ledger_journalentry j JOIN tenants_branch b ON b.id=j.branch_id
                JOIN tenants_legalcompany c ON c.id=b.legal_company_id JOIN ledger_companybook k ON k.legal_company_id=c.id
                WHERE j.id=NEW.journal_id AND b.tenant_id=j.tenant_id AND c.tenant_id=j.tenant_id
                    AND c.id=NEW.legal_company_id AND c.currency=NEW.currency AND j.date<k.starts_on
                    AND j.status IN ('POSTED','REVERSED') AND j.book_company_id IS NULL AND j.book_currency='') THEN
                RAISE EXCEPTION 'Historical evidence does not match the journal company' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER ledger_attribution_guard BEFORE INSERT OR UPDATE OR DELETE ON ledger_historicaljournalevidence
            FOR EACH ROW EXECUTE FUNCTION ledger_evidence_guard();
        CREATE TRIGGER ledger_cutover_guard BEFORE UPDATE OR DELETE ON ledger_companybook
            FOR EACH ROW EXECUTE FUNCTION ledger_evidence_guard();
    ''')


def remove(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute('''
        DROP TRIGGER ledger_cutover_guard ON ledger_companybook;
        DROP TRIGGER ledger_attribution_guard ON ledger_historicaljournalevidence;
        DROP FUNCTION ledger_evidence_guard();
        DROP TRIGGER ledger_period_company_scope ON ledger_fiscalperiod;
        DROP TRIGGER ledger_account_company_scope ON ledger_account;
        DROP FUNCTION ledger_company_scope_guard();
        ALTER TABLE ledger_fiscalperiod DROP CONSTRAINT ledger_period_company_tenant_fk;
        ALTER TABLE ledger_account DROP CONSTRAINT ledger_account_company_tenant_fk;
    ''')


class Migration(migrations.Migration):
    dependencies = [('ledger', '0005_historical_book_evidence')]
    operations = [migrations.RunPython(install, remove)]
