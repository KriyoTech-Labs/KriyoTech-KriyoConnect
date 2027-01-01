"""Index requested features against source candidates; never assert completion."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

OUT = Path(__file__).resolve().parents[1]
MODULES = {
    4: ['tenants', 'accounts', 'admin_console', 'audit', 'notifications', 'invoices'],
    5: ['admin_console'], 6: ['sales_crm', 'commercial'],
    7: ['ledger', 'invoices', 'payments', 'phase3', 'settlements', 'rule_reconciliation'],
    8: ['procurement', 'vendors'], 9: ['inventory', 'fleet'],
    10: ['inventory', 'reconciliation', 'fleet'], 11: ['hr'],
    12: ['fleet', 'commercial', 'fleet_trips', 'fleet_vehicles'],
    13: ['sales_crm', 'contracts', 'hr'], 14: ['exceptions_app', 'communications'],
    15: ['sales_crm', 'communications'], 16: ['commercial', 'admin_console'],
    17: ['payments', 'inventory'], 18: ['documents', 'contracts'],
    19: ['communications', 'notifications', 'inbound_email'],
    20: ['business_analytics', 'exports_app'], 21: ['hr', 'sales_crm', 'approvals', 'reconciliation'],
    22: ['phase3', 'fleet', 'sales_crm', 'invoices'], 23: ['invoices', 'hr'],
    24: ['fleet', 'fleet_tracking', 'hr'], 25: ['healthcare', 'fleet_ev'],
    26: ['config', 'invoices', 'admin_console'], 27: ['tenants', 'accounts', 'ledger', 'inventory'],
    28: ['phase3', 'erp', 'communications', 'config'], 29: ['accounts', 'config', 'audit'],
}
FRONT = {4: ['settings', 'users', 'branches'], 5: ['billing'], 6: ['crm'], 7: ['accounting', 'banking', 'payments'],
         8: ['purchase-orders', 'grns', 'vendors'], 9: ['warehouse'], 10: ['warehouse', 'fleet'], 11: ['hr'],
         12: ['fleet', 'control-tower'], 13: ['crm/tasks', 'contracts'], 14: ['exceptions'], 15: ['crm/campaigns'],
         16: [], 17: [], 18: ['contracts'], 19: ['notifications', 'email-intake'], 20: ['analytics'],
         21: ['approval-rules', 'hr'], 22: ['ai'], 23: ['custom-fields'], 24: ['fleet'],
         25: ['healthcare'], 26: ['dashboard'], 27: [], 28: ['integrations'], 29: ['account-security']}


def tokens(value):
    return set(re.findall(r'[a-z]{3,}', re.sub(r'([a-z])([A-Z])', r'\1 \2', value).lower())) - {
        'management', 'support', 'integration', 'tracking', 'configuration', 'custom', 'tenant', 'based'}


def run(request):
    inventory = json.loads((OUT / 'SOURCE_INVENTORY.json').read_text(encoding='utf-8'))['files']
    features = []
    section, module, group = 0, '', ''
    for line in request.read_text(encoding='utf-8-sig').splitlines():
        heading = re.match(r'## (\d+)\. (.+)', line)
        if heading:
            section, module = int(heading[1]), heading[2]
            group = ''
        if line.startswith('### '):
            group = line.removeprefix('### ')
        if section not in MODULES or not line.startswith('- '):
            continue
        name = line[2:].strip()
        if not name:
            continue
        files = [f for f in inventory if any(f['path'].startswith(f'backend/{m}/') for m in MODULES[section])
                 and '/migrations/' not in f['path'] and not f.get('scaffold')]
        wanted = tokens(name)
        candidates = []
        for f in files:
            symbols = f.get('classes', []) + f.get('functions', [])
            overlap = max((len(tokens(symbol) & wanted) for symbol in symbols), default=0)
            if overlap:
                candidates.append((overlap, f))
        candidates.sort(key=lambda pair: (-pair[0], pair[1]['path']))
        selected = [f for _, f in candidates[:6]]
        front = [f['path'] for f in inventory if f['path'].startswith('Frontend/src/') and
                 any(f'/{p}/' in f['path'] for p in FRONT.get(section, [])) and
                 (f['path'].endswith('page.tsx') or f['path'].endswith('workspace.tsx'))][:6]
        feature_id = f'ERP-{section:02d}-{sum(f["section"] == section for f in features) + 1:03d}'
        row = {
            'id': feature_id, 'section': section, 'module': module, 'group': group, 'feature': name,
            'status': 'PARTIAL' if selected else 'NEEDS_INTEGRATION',
            'verification': 'PROVISIONAL: symbol candidates only; manual functional mapping and runtime acceptance pending.',
            'frontend_paths': front, 'backend_paths': [f['path'] for f in selected],
            'database_models': [m['name'] for f in selected for m in f.get('models', [])],
            'api_endpoints': [r for f in files for r in f.get('routes', [])
                              if tokens(str(r)) & wanted][:8],
            'missing_functionality': 'Feature-specific acceptance unverified. See module assessment and roadmap; no candidate does not establish absence.',
            'dependencies': MODULES[section],
            'security_requirements': 'Active membership, tenant and branch scope, role/object authorization, entitlements; audit consequential changes.',
            'priority': 'P0' if section in {4, 7, 27, 29} else 'P1' if section in {5, 6, 8, 9, 11, 12, 18, 28} else 'P2',
            'test_coverage': 'Not verified; candidate tests: ' + ', '.join(f['path'] for f in files if f.get('tests'))[:1400],
            'estimated_complexity': 'Unestimated pending functional mapping',
            'acceptance_criteria': f'{name}: persistent end-to-end workflow, validated inputs/errors, tenant/branch/role isolation, applicable audit events, passing regression and frontend tests.',
        }
        reviewed_reports = {
            'Trial balance': 'Historical balances retain reversed originals; complete report UI and permissions acceptance remain pending.',
            'Profit and loss statement': 'Contra revenue, expense and COGS signs repaired; complete report UI and permissions acceptance remain pending.',
            'Balance sheet': 'Contra assets, liabilities and equity signs repaired; configurable fiscal-year earnings and complete report UI remain pending.',
            'Reversal entries': 'Atomic audited reversal service uses its own date and period, preserves original amounts and prevents duplicate reversal. Complete frontend acceptance remains pending.',
            'Accounting period locking': 'Atomic close/lock/reopen services enforce company and branch restrictions and finalize/invalidate snapshots. Full mounted administration workflow remains pending.',
        }
        if section == 7 and name in reviewed_reports:
            row.update({
                'status': 'PARTIAL',
                'verification': 'Manually reviewed service-level repair; not full feature acceptance.',
                'backend_paths': ['backend/ledger/models.py', 'backend/ledger/services.py', 'backend/ledger/posting.py', 'backend/ledger/guards.py', 'backend/ledger/test_reporting.py', 'backend/ledger/test_posting.py'],
                'frontend_paths': [],
                'database_models': ['Account', 'JournalEntry', 'JournalEntryLine'],
                'api_endpoints': [],
                'missing_functionality': reviewed_reports[name],
                'test_coverage': '13 read-side and 21 posting/period cases cover PostgreSQL calculations, permissions, rollback and actual concurrency. Full frontend acceptance is separate.',
                'estimated_complexity': 'M for report service repair; remaining workflow scope not estimated',
            })
        if section == 7 and name == 'Double-entry bookkeeping':
            row['status'] = 'PARTIAL'
            row['verification'] = 'Canonical transaction-locked posting service replaces the prior DRAFT-validation defect; PostgreSQL service acceptance is tested.'
            row['backend_paths'] = ['backend/ledger/models.py', 'backend/ledger/services.py', 'backend/ledger/posting.py', 'backend/ledger/guards.py', 'backend/ledger/test_posting.py']
            row['missing_functionality'] = 'Full accounting workflow/UI acceptance, fiscal-year configuration and privileged maintenance/database-level hardening remain pending.'
        features.append(row)
    (OUT / 'FEATURE_MATRIX.json').write_text(json.dumps(features, indent=2, ensure_ascii=False), encoding='utf-8')
    counts = Counter(f['status'] for f in features)
    lines = ['# Feature matrix', '',
             'Request-level discovery backlog, not a verified parity score. Every bullet in sections 4–29 is indexed, including architectural requirements. Duplicate requirements retain distinct IDs.', '',
             '**Classification is provisional.** PARTIAL means related source candidates exist; NEEDS_INTEGRATION means mapping is unresolved. Neither establishes functional coverage. No feature is marked MISSING from a failed keyword match. No feature is marked IMPLEMENTED without the full definition of done.', '',
             'Full rows in FEATURE_MATRIX.json contain module, subgroup, feature, status, frontend/backend candidates, models, local API declarations, gaps, dependencies, security, priority, test evidence, complexity and acceptance criteria. Paths and endpoints are candidate evidence, not verified feature ownership; API patterns must be resolved against the active root.', '',
             f'Indexed requirements: {len(features)}. Provisional statuses: {dict(counts)}. Verified IMPLEMENTED: 0. Verified completion percentage: **not established**; 0 accepted features is an evidence count, not a claim that the existing product has zero functionality.', '',
             '| ID | Module / group | Requirement | Provisional status | Priority |', '|---|---|---|---|---|']
    for f in features:
        lines.append(f"| {f['id']} | {f['module']} / {f['group']} | {f['feature'].replace('|', '/')} | {f['status']} | {f['priority']} |")
    lines += ['', 'Status vocabulary: IMPLEMENTED, PARTIAL, MISSING, BROKEN, DUPLICATE, NEEDS_REFACTOR, NEEDS_INTEGRATION, NOT_APPLICABLE, BLOCKED. Confirmed defects/duplicates are recorded in CODEBASE_AUDIT and SECURITY_AUDIT; feature-level reassignment requires manual evidence.', '']
    (OUT / 'FEATURE_MATRIX.md').write_text('\n'.join(lines), encoding='utf-8')
    print(json.dumps({'indexed_requirements': len(features), 'provisional_counts': counts}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('request', type=Path)
    run(parser.parse_args().request)
