"""Summarize outcome-level before/after results without capturing test data."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import argparse
import re

OUT = Path(__file__).resolve().parents[1]


def outcomes(data):
    result = {}
    for row in data['results']:
        state = 'error' if row['outcome'] == 'failed' and row['phase'] != 'call' else row['outcome']
        old = result.get(row['nodeid'])
        if old not in {'failed', 'error'}:
            result[row['nodeid']] = state
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--before', default='TEST_BASELINE_BEFORE.json')
    parser.add_argument('--after', default='TEST_BASELINE_AFTER.json')
    parser.add_argument('--name', default='TEST_BASELINE')
    options = parser.parse_args()
    if not re.fullmatch(r'[A-Z][A-Z0-9_]{0,70}', options.name):
        raise SystemExit('Output name must use uppercase letters, digits and underscores.')
    before_data = json.loads((OUT / options.before).read_text(encoding='utf-8'))
    after_data = json.loads((OUT / options.after).read_text(encoding='utf-8'))
    if before_data.get('migrations') != after_data.get('migrations'):
        raise SystemExit('Compare snapshots with the same migration mode.')
    migrated = bool(before_data.get('migrations'))
    before, after = outcomes(before_data), outcomes(after_data)
    common = before.keys() & after.keys()
    regressions = sorted(node for node in common if before[node] == 'passed' and after[node] in {'failed', 'error'})
    resolved = sorted(node for node in common if before[node] in {'failed', 'error'} and after[node] == 'passed')
    added, removed = sorted(after.keys() - before.keys()), sorted(before.keys() - after.keys())
    summary = {
        'before': dict(Counter(before.values())), 'after': dict(Counter(after.values())),
        'previously_passing_now_failing': regressions, 'previously_failing_now_passing': resolved,
        'added': {node: after[node] for node in added}, 'removed': removed,
        'scope': 'Outcome comparison only. Existing failed tests can still hide additional defects; failure causes are not proven identical.',
    }
    (OUT / f'{options.name}_COMPARISON.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    method = 'historical migrations enabled' if migrated else 'schema synchronization (`--nomigrations`)'
    title = 'Migration-backed backend test baseline comparison' if migrated else 'Backend test baseline comparison'
    lines = [f'# {title}', '',
        f'Both runs use disposable local PostgreSQL databases with {method}, test queues/email, temporary media storage and external provider connections blocked. These runs do not establish frontend/browser or production acceptance.', '',
        '| Outcome | Before | After |', '|---|---:|---:|']
    for state in ['passed', 'failed', 'error', 'skipped']:
        lines.append(f"| {state} | {summary['before'].get(state, 0)} | {summary['after'].get(state, 0)} |")
    lines += ['', f'Collected before: {before_data["collected"]}; after: {after_data["collected"]}.',
              f'Previously passing cases now failing/error: **{len(regressions)}**.',
              f'Previously failing/error cases now passing: **{len(resolved)}**.',
              f'Added cases: {len(added)}; removed cases: {len(removed)}.', '', summary['scope'], '',
              '## Remaining failures by module', '', '| Module | Failed | Setup/teardown errors |', '|---|---:|---:|']
    groups = defaultdict(Counter)
    for node, state in after.items():
        if state in {'failed', 'error'}:
            groups[node.split('/')[0]][state] += 1
    for module, counts in sorted(groups.items()):
        lines.append(f"| {module} | {counts['failed']} | {counts['error']} |")
    for title, nodes in [('Regressions from passing cases', regressions), ('Resolved cases', resolved),
                         ('New cases', added), ('Removed cases', removed)]:
        lines += ['', f'## {title}', '']
        lines += [f'- `{node}`' for node in nodes] or ['None.']
    lines += ['', f'Individual node outcomes are retained in {options.before} and {options.after}. Existing failure/skip outcomes are retained; see added/removed cases above. Opt-in browser acceptance is separate.', '']
    (OUT / f'{options.name}.md').write_text('\n'.join(lines), encoding='utf-8')
    print(json.dumps({key: value for key, value in summary.items() if key in {'before', 'after'}}))
    print(json.dumps({'regressions': len(regressions), 'resolved': len(resolved), 'added': len(added), 'removed': len(removed)}))


if __name__ == '__main__':
    main()
