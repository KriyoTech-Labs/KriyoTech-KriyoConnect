"""Read-only source inventory. Never reads environment files, keys or runtime data."""
import ast
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / 'docs' / 'erp'
SKIP = {'.git', '.venv', 'venv', 'node_modules', '.next', '__pycache__',
        '.pytest_cache', 'media', 'private_media', 'staticfiles', 'output',
        'tmp', 'Google_Keys', '.dev-runtime', '.terraform', 'provider-models'}


def source_paths():
    for directory, dirs, names in os.walk(ROOT):
        dirs[:] = [name for name in dirs if name not in SKIP]
        for name in names:
            yield Path(directory) / name


def run():
    files = []
    for path in source_paths():
        rel = path.relative_to(ROOT)
        if any(part in SKIP for part in rel.parts) or rel.parts[:2] == ('docs', 'erp'):
            continue
        if not path.is_file() or path.suffix not in {'.py', '.ts', '.tsx', '.yml', '.yaml', '.tf', '.json', '.md'}:
            continue
        if path.name.startswith('.env') or any(word in path.name.lower() for word in ('credential', 'secret', 'service-account')):
            continue
        if path.stat().st_size > 1_000_000 or path.name.endswith('lock.json'):
            continue
        source = path.read_text(encoding='utf-8-sig', errors='replace')
        row = {'path': rel.as_posix(), 'lines': len(source.splitlines())}
        if path.suffix == '.py':
            try:
                tree = ast.parse(source)
                compile(tree, str(rel), 'exec')
                row['classes'] = [n.name for n in tree.body if isinstance(n, ast.ClassDef)]
                row['functions'] = [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
                row['scaffold'] = not any(isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef, ast.Assign, ast.AnnAssign)) for n in tree.body)
                row['models'] = []
                row['routes'] = []
                for n in ast.walk(tree):
                    if isinstance(n, ast.ClassDef) and any(ast.unparse(b).endswith('models.Model') for b in n.bases):
                        fields = {}
                        for item in n.body:
                            if isinstance(item, ast.Assign) and isinstance(item.value, ast.Call):
                                call = item.value
                                fields[ast.unparse(item.targets[0])] = {
                                    'type': ast.unparse(call.func),
                                    'relation': call.args[0].value if call.args and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str) else None,
                                }
                        row['models'].append({'name': n.name, 'fields': fields})
                    if isinstance(n, ast.Call) and ast.unparse(n.func) in {'path', 're_path'} and n.args and isinstance(n.args[0], ast.Constant):
                        row['routes'].append({'pattern': n.args[0].value, 'target': ast.unparse(n.args[1]) if len(n.args) > 1 else ''})
                row['tests'] = [n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith('test_')]
            except SyntaxError as error:
                row['parse_error'] = {'line': error.lineno, 'message': error.msg}
        files.append(row)
    files.sort(key=lambda row: row['path'])
    OUT.mkdir(parents=True, exist_ok=True)
    data = {'scope': 'Static source inventory; symbols are evidence candidates, not runtime verification.',
            'exclusions': sorted(SKIP), 'files': files}
    (OUT / 'SOURCE_INVENTORY.json').write_text(json.dumps(data, indent=2), encoding='utf-8')
    modules = {}
    for row in files:
        parts = row['path'].split('/')
        if parts[0] == 'backend' and len(parts) > 2:
            key = '/'.join(parts[:2])
            group = modules.setdefault(key, {'files': 0, 'models': [], 'tests': 0, 'scaffolds': 0, 'routes': 0})
            group['files'] += 1
            group['models'].extend(m['name'] for m in row.get('models', []))
            group['tests'] += len(row.get('tests', []))
            group['scaffolds'] += int(row.get('scaffold', False))
            group['routes'] += len(row.get('routes', []))
    lines = ['# Recursive source inventory', '', 'Generated with `python docs/erp/tools/inventory.py`. Runtime data and secrets are excluded.', '',
             '| Module | Files | Direct Model subclasses | Test functions | Scaffold files | Route declarations |',
             '|---|---:|---:|---:|---:|---:|']
    for key, group in sorted(modules.items()):
        lines.append(f"| {key} | {group['files']} | {len(group['models'])} | {group['tests']} | {group['scaffolds']} | {group['routes']} |")
    lines += ['', 'Full file paths, model fields/relations, route declarations and test names are in SOURCE_INVENTORY.json.',
              'Direct model declarations include abstract bases and exclude indirect subclasses. Use REGISTERED_MODELS.json for the loaded Django model graph.',
              'Route patterns are local declarations; resolve against config/urls/root.py before treating them as reachable.',
              'Tests listed here were discovered statically, not necessarily executed.', '']
    (OUT / 'SOURCE_INVENTORY.md').write_text('\n'.join(lines), encoding='utf-8')
    print(json.dumps({'files': len(files), 'models': sum(len(r.get('models', [])) for r in files),
                      'test_functions': sum(len(r.get('tests', [])) for r in files),
                      'parse_errors': [r['path'] for r in files if 'parse_error' in r]}))


if __name__ == '__main__':
    run()
